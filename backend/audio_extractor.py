import os
import yt_dlp
import logging
from backend.cookie_helper import apply_cookies_to_opts

logger = logging.getLogger(__name__)

def extract_audio(youtube_url: str, output_dir: str) -> str:
    """
    Downloads only the audio stream of a YouTube video using yt-dlp.
    Saves the file to output_dir and returns the absolute path to the downloaded file.
    """
    os.makedirs(output_dir, exist_ok=True)
    
    ydl_opts = {
        'format': 'bestaudio[ext=m4a]/bestaudio/best',
        'outtmpl': os.path.join(output_dir, '%(id)s.%(ext)s'),
        'quiet': True,
        'no_warnings': True,
    }
    
    ydl_opts = apply_cookies_to_opts(ydl_opts)
    
    logger.info(f"Iniciando download do áudio para a URL: {youtube_url}")
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(youtube_url, download=True)
        filename = ydl.prepare_filename(info)
        
        # Verify file existence and return absolute path
        abs_path = os.path.abspath(filename)
        if os.path.exists(abs_path):
            logger.info(f"Áudio baixado com sucesso: {abs_path}")
            return abs_path
        else:
            raise FileNotFoundError(f"Falha ao localizar o arquivo de áudio baixado: {abs_path}")
