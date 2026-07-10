import os
import subprocess
import json
import logging
import yt_dlp
from backend.cookie_helper import apply_cookies_to_opts

logger = logging.getLogger(__name__)

def get_video_dimensions(file_path: str) -> tuple[int, int]:
    """
    Uses ffprobe to detect the width and height of the video.
    """
    cmd = [
        'ffprobe', '-v', 'quiet',
        '-print_format', 'json',
        '-show_streams', file_path
    ]
    try:
        logger.info(f"Obtendo dimensões do vídeo com ffprobe para: {file_path}")
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        for stream in data.get('streams', []):
            if stream.get('codec_type') == 'video':
                width = int(stream.get('width'))
                height = int(stream.get('height'))
                logger.info(f"Dimensões detectadas: {width}x{height}")
                return width, height
    except Exception as e:
        logger.error(f"Erro ao rodar ffprobe: {e}")
    
    # Fallback padrão
    return 1920, 1080

def download_video_segment(youtube_url: str, start_time: float, end_time: float, output_path: str) -> str:
    """
    Downloads only the specified segment of the YouTube video using yt-dlp's download_ranges option.
    """
    # Remove o arquivo temporário anterior se existir
    if os.path.exists(output_path):
        os.remove(output_path)

    # Configuração do yt-dlp para baixar apenas o trecho do vídeo com áudio mesclado
    ydl_opts = {
        # Limita a 720p para economizar banda e tempo de processamento, mas com formatos flexíveis
        'format': 'bestvideo[height<=720]+bestaudio/best/best[height<=720]/best',
        'outtmpl': output_path,
        'download_ranges': lambda info_dict, self: [{
            'start_time': start_time,
            'end_time': end_time,
            'title': 'cut_segment',
        }],
        'force_keyframes_at_cuts': True,
        'external_downloader': 'ffmpeg',
        'quiet': True,
        'no_warnings': True,
    }

    ydl_opts = apply_cookies_to_opts(ydl_opts)

    logger.info(f"Iniciando download do trecho de vídeo ({start_time}s a {end_time}s)...")
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([youtube_url])
    
    # Alguns formatos podem baixar em formatos diferentes, verificamos o arquivo gerado
    # Se o nome do arquivo final tiver a extensão mudada ou se foi salvo exatamente no output_path
    if os.path.exists(output_path):
        logger.info(f"Trecho de vídeo baixado com sucesso: {output_path}")
        return output_path
    
    # Caso yt-dlp tenha adicionado extensão extra (ex: .temp.mp4, .webm, .mkv ou similar)
    dir_name = os.path.dirname(output_path)
    base_name = os.path.basename(output_path)
    base_no_ext = os.path.splitext(base_name)[0]
    for f in os.listdir(dir_name):
        if f.startswith(base_no_ext) and f.endswith(('.mp4', '.webm', '.mkv', '.mp4.webm')):
            found_path = os.path.join(dir_name, f)
            logger.info(f"Trecho de vídeo encontrado em caminho alternativo: {found_path}")
            return found_path

    raise FileNotFoundError("Não foi possível localizar o vídeo baixado pelo yt-dlp.")

def split_subtitles_into_micro_segments(subtitles: list, max_words: int = 3) -> list:
    """
    Splits subtitle segments into micro-segments containing at most `max_words` words.
    Timestamps are distributed proportionally based on word count.
    """
    micro_segments = []
    for sub in subtitles:
        sub_data = sub if isinstance(sub, dict) else sub.model_dump()
        text = sub_data.get('text', '').strip()
        words = text.split()
        if not words:
            continue
            
        start_time = sub_data.get('start_time', 0.0)
        end_time = sub_data.get('end_time', 0.0)
        duration = max(0.1, end_time - start_time)
        
        num_words = len(words)
        if num_words <= max_words:
            micro_segments.append(sub_data)
            continue
            
        word_duration = duration / num_words
        
        for i in range(0, num_words, max_words):
            chunk_words = words[i : i + max_words]
            chunk_text = " ".join(chunk_words)
            
            chunk_start = start_time + (i * word_duration)
            chunk_end = start_time + (min(i + max_words, num_words) * word_duration)
            
            micro_segments.append({
                'start_time': chunk_start,
                'end_time': chunk_end,
                'text': chunk_text
            })
            
    return micro_segments

def write_srt_file(subtitles: list, srt_path: str, start_offset: float):
    """
    Writes a list of subtitle segments into a .srt file.
    Timestamps are adjusted to be relative to the padded start_offset.
    """
    # Divide as legendas em blocos pequenos de no máximo 3 palavras para visualização dinâmica
    subtitles = split_subtitles_into_micro_segments(subtitles, max_words=3)

    logger.info(f"Escrevendo arquivo de legendas SRT: {srt_path} (Ajuste de offset: {start_offset}s)")
    with open(srt_path, 'w', encoding='utf-8') as f:
        for i, sub in enumerate(subtitles):
            # Trata se for objeto Pydantic ou dicionário simples
            sub_data = sub if isinstance(sub, dict) else sub.model_dump()
            
            # Ajusta o tempo relativo ao início do novo vídeo recortado
            rel_start = max(0.0, sub_data['start_time'] - start_offset)
            rel_end = max(0.0, sub_data['end_time'] - start_offset)
            
            # Converte segundos para formato SRT: HH:MM:SS,mmm
            def format_time(seconds):
                h = int(seconds // 3600)
                m = int((seconds % 3600) // 60)
                s = int(seconds % 60)
                ms = int((seconds - int(seconds)) * 1000)
                return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
            
            f.write(f"{i + 1}\n")
            f.write(f"{format_time(rel_start)} --> {format_time(rel_end)}\n")
            f.write(f"{sub_data['text'].strip()}\n\n")

def create_vertical_cut(youtube_url: str, start_time: float, end_time: float, output_path: str, subtitles: list = None, layout: str = "vertical", webcam_position: str = "top_left") -> str:
    """
    Downloads the segment (with padding) and crops/stacks it into vertical 9:16 format with subtitles using FFmpeg.
    """
    # 2 segundos de margem antes e depois (padding) para conclusões melhores
    padded_start = max(0.0, start_time - 2.0)
    padded_end = end_time + 2.0
    
    temp_segment_path = output_path.replace(".mp4", "_temp_raw.mp4")
    srt_path = None
    
    try:
        # 1. Baixar apenas o trecho do vídeo bruto com padding
        raw_video_path = download_video_segment(youtube_url, padded_start, padded_end, temp_segment_path)
        
        # 2. Obter dimensões para aplicar o crop de forma inteligente
        width, height = get_video_dimensions(raw_video_path)
        aspect_ratio = width / height
        
        # 3. Gerar arquivo de legenda temporário se houver dados
        if subtitles:
            srt_path = output_path.replace(".mp4", ".srt")
            write_srt_file(subtitles, srt_path, padded_start)
            # Usa caminho relativo para evitar conflito de escape de colons no FFmpeg
            relative_srt_path = os.path.relpath(srt_path).replace("\\", "/")
        
        if layout == "split":
            logger.info(f"Aplicando layout Split-Screen (Webcam: {webcam_position}, Gameplay centralizada)...")
            
            # 1. Cálculo da Câmera (Webcam) - proporcional e divisível por 2
            cw = (int(width * 0.33) // 2) * 2
            ch = (int(height * 0.44) // 2) * 2
            
            if webcam_position == "top_left":
                cx = 0
                cy = 0
            elif webcam_position == "top_right":
                cx = ((width - cw) // 2) * 2
                cy = 0
            elif webcam_position == "bottom_left":
                cx = 0
                cy = ((height - ch) // 2) * 2
            elif webcam_position == "bottom_right":
                cx = ((width - cw) // 2) * 2
                cy = ((height - ch) // 2) * 2
            else:
                cx = 0
                cy = 0
            
            # Protege contra overflow/underflow de posições
            cx = max(0, min(cx, width - cw))
            cy = max(0, min(cy, height - ch))
                
            # 2. Cálculo da Gameplay
            gh = (height // 2) * 2
            gw = (int(height * (1080 / 1110)) // 2) * 2
            gx = ((width - gw) // 2) * 2
            gx = max(0, min(gx, width - gw))
            gy = 0
            
            # Filtro complexo de empilhamento vertical 9:16 (1080x1920)
            filter_complex = (
                f"[0:v]crop={gw}:{gh}:{gx}:{gy},scale=1080:1110[game];"
                f"[0:v]crop={cw}:{ch}:{cx}:{cy},scale=1080:810[cam];"
                f"[game]pad=1080:1920:0:810[bg];"
                f"[bg][cam]overlay=0:0"
            )
            
            if srt_path:
                filter_complex += f",subtitles='{relative_srt_path}':force_style='Alignment=2,MarginV=80,FontSize=18,Fontname=Liberation Sans,Bold=1,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,Outline=2'"
                
            cmd = [
                'ffmpeg', '-y',
                '-ss', '0',
                '-i', raw_video_path,
                '-filter_complex', filter_complex,
                '-af', 'asetpts=PTS-STARTPTS',
                '-c:v', 'libx264',
                '-profile:v', 'high',
                '-level:v', '4.2',
                '-preset', 'superfast',
                '-crf', '23',
                '-c:a', 'aac',
                '-b:a', '128k',
                output_path
            ]
        else:
            # Se já for vertical (menor que 1:1), apenas renomeamos ou copiamos
            if aspect_ratio < 0.8:
                logger.info("O vídeo já está no formato vertical ou quadrado. Pulando o crop e apenas copiando.")
                
                # Constrói o filtro de vídeo (incluindo legendas se disponíveis)
                vf_filter = "setpts=PTS-STARTPTS"
                if srt_path:
                    vf_filter += f",subtitles='{relative_srt_path}':force_style='Alignment=2,MarginV=80,FontSize=18,Fontname=Liberation Sans,Bold=1,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,Outline=2'"
                    
                cmd = [
                    'ffmpeg', '-y',
                    '-ss', '0',               # Reinicia o tempo de decodificação no input
                    '-i', raw_video_path,
                    '-vf', vf_filter,
                    '-af', 'asetpts=PTS-STARTPTS', # Reinicia estampas de tempo do áudio
                    '-c:v', 'libx264',
                    '-preset', 'superfast',   # Processamento super rápido
                    '-crf', '23',
                    '-c:a', 'aac',
                    output_path
                ]
            else:
                # Vídeo é horizontal (w > h), aplica o crop centralizado para 9:16
                logger.info("Vídeo horizontal detectado. Aplicando filtro de crop centralizado para 9:16...")
                
                crop_filter = "crop=w='trunc(ih*9/16/2)*2':h='trunc(ih/2)*2':x='(iw-ow)/2':y='0',setpts=PTS-STARTPTS"
                if srt_path:
                    crop_filter += f",subtitles='{relative_srt_path}':force_style='Alignment=2,MarginV=80,FontSize=18,Fontname=Liberation Sans,Bold=1,PrimaryColour=&H0000FFFF,OutlineColour=&H00000000,Outline=2'"
                
                cmd = [
                    'ffmpeg', '-y',
                    '-ss', '0',               # Reinicia o tempo de decodificação no input
                    '-i', raw_video_path,
                    '-vf', crop_filter,
                    '-af', 'asetpts=PTS-STARTPTS', # Reinicia estampas de tempo do áudio
                    '-c:v', 'libx264',
                    '-profile:v', 'high',
                    '-level:v', '4.2',
                    '-preset', 'superfast',   # Processamento super rápido
                    '-crf', '23',
                    '-c:a', 'aac',
                    '-b:a', '128k',
                    output_path
                ]
            
        logger.info(f"Executando comando FFmpeg: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        logger.info("FFmpeg processou o vídeo com sucesso!")
        
        return os.path.abspath(output_path)
        
    finally:
        # Garante a limpeza dos arquivos temporários locais
        if os.path.exists(temp_segment_path):
            try:
                os.remove(temp_segment_path)
                logger.info(f"Arquivo temporário de vídeo removido: {temp_segment_path}")
            except Exception as e:
                logger.error(f"Erro ao remover arquivo temporário de vídeo: {e}")
                
        if srt_path and os.path.exists(srt_path):
            try:
                os.remove(srt_path)
                logger.info(f"Legenda temporária removida: {srt_path}")
            except Exception as e:
                logger.error(f"Erro ao remover legenda temporária: {e}")
