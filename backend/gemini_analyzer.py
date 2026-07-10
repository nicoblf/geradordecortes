import time
import json
import logging
import mimetypes
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

# Registra os tipos de áudio comuns caso não estejam mapeados no sistema operacional (comum no Debian/Slim)
mimetypes.add_type('audio/mp4', '.m4a')
mimetypes.add_type('audio/mpeg', '.mp3')
mimetypes.add_type('audio/wav', '.wav')
mimetypes.add_type('audio/webm', '.webm')

logger = logging.getLogger(__name__)

class SubtitleSegment(BaseModel):
    start_time: float = Field(description="Tempo de início da fala em segundos, relativo ao início do vídeo original (ex: 120.5)")
    end_time: float = Field(description="Tempo de fim da fala em segundos, relativo ao início do vídeo original (ex: 122.1)")
    text: str = Field(description="O texto curto falado nesse exato intervalo (máximo de 3 a 5 palavras para manter a legenda dinâmica)")

# Definimos o esquema esperado da resposta usando Pydantic para garantir validação forte pela API do Gemini
class SingleCut(BaseModel):
    start_time: float = Field(description="Tempo de início do corte em segundos (ex: 120.5)")
    end_time: float = Field(description="Tempo de fim do corte em segundos (ex: 165.0)")
    title: str = Field(description="Um título chamativo, curto e atraente para o corte")
    justification: str = Field(description="Breve justificativa de por que esse trecho é engajador")
    subtitles: list[SubtitleSegment] = Field(description="Lista completa e sequencial de legendas faladas DENTRO desse trecho")

class MultiCutAnalysis(BaseModel):
    cuts: list[SingleCut] = Field(description="Lista de cortes sugeridos, ordenados do mais engajador para o menos engajador")

def analyze_audio(audio_path: str, num_cuts: int, duration_opt: str) -> dict:
    """
    Uploads the audio file to the Gemini API, waits for processing,
    requests a structured analysis to find multiple clips (up to num_cuts),
    and returns the structured JSON data.
    """
    logger.info("Inicializando o cliente Gemini API...")
    # O genai.Client() busca automaticamente a variável GEMINI_API_KEY do ambiente
    client = genai.Client()
    
    # Determina o mime type de forma segura e explícita
    mime_type, _ = mimetypes.guess_type(audio_path)
    if not mime_type:
        if audio_path.endswith('.m4a'):
            mime_type = 'audio/mp4'
        elif audio_path.endswith('.webm'):
            mime_type = 'audio/webm'
        else:
            mime_type = 'audio/mpeg'
            
    logger.info(f"Fazendo upload do áudio para o Gemini: {audio_path} (Mime-type: {mime_type})")
    audio_file = client.files.upload(
        file=audio_path,
        config=types.UploadFileConfig(mime_type=mime_type)
    )
    
    try:
        # Aguarda o processamento do arquivo de áudio pela API (essencial para arquivos maiores)
        logger.info("Aguardando processamento do arquivo de áudio...")
        while audio_file.state.name == "PROCESSING":
            time.sleep(2)
            audio_file = client.files.get(name=audio_file.name)
            logger.info(f"Status atual do arquivo: {audio_file.state.name}")
            
        if audio_file.state.name == "FAILED":
            raise ValueError("O processamento do arquivo de áudio falhou no Gemini.")
            
        # Ajusta a duração conforme a opção fornecida pelo usuário
        if duration_opt == "30":
            duration_rule = "Cada corte deve ter uma duração obrigatória de aproximadamente 30 segundos (entre 28 e 35 segundos)."
        elif duration_opt == "60":
            duration_rule = "Cada corte deve ter uma duração obrigatória de aproximadamente 60 segundos (entre 55 e 70 segundos)."
        else:
            duration_rule = "Cada corte deve ter uma duração flexível de no mínimo 30 segundos e no máximo 60 segundos."

        prompt = f"""
        Você é um editor de vídeo profissional especializado em vídeos curtos (Shorts/Reels/TikToks).
        Analise o áudio deste vídeo e identifique exatamente até {num_cuts} trechos de maior engajamento, dinâmicos ou importantes.
        
        Regras cruciais para a escolha dos cortes e legendagem:
        1. Identifique até {num_cuts} trechos diferentes.
        2. {duration_rule}
           - IMPORTANTE: Se a duração escolhida for 60 segundos, a diferença entre `end_time` e `start_time` de cada corte DEVE ser de pelo menos 55 segundos. Não gere cortes curtos de 5, 10 ou 15 segundos.
           - IMPORTANTE: Se a duração escolhida for 30 segundos, a diferença entre `end_time` e `start_time` de cada corte DEVE ser de pelo menos 28 segundos.
        3. Os trechos sugeridos devem ser DISTINTOS e não devem se sobrepor temporalmente.
        4. Cada corte selecionado deve conter uma ideia ou raciocínio completo (início, meio e fim). Priorize a conclusão lógica do pensamento.
        5. Certifique-se de que os tempos de início e fim sejam precisos para não cortar palavras no meio.
        6. Transcreva apenas as falas principais ocorridas DENTRO de cada trecho selecionado na propriedade `subtitles`. Divida as falas em frases de tamanho médio (de 8 a 15 palavras por segmento, durando entre 3.0 e 5.0 segundos cada) para manter o arquivo leve e evitar truncamento do JSON. Limite a no máximo 15 segmentos de legenda por corte. Garanta que os tempos `start_time` e `end_time` correspondam precisamente ao áudio.
        
        Retorne a resposta estritamente no formato JSON estruturado conforme o esquema definido, contendo a lista de cortes ordenados por engajamento.
        """
        
        # Configura as configurações de segurança para serem o mais permissivas possível
        # para evitar bloqueios em vídeos com piadas, linguagem informal ou jogos.
        safety_settings = [
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
        ]

        logger.info(f"Enviando requisição de geração para o Gemini (Cortes desejados: {num_cuts}, Duração: {duration_opt})...")
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[audio_file, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=MultiCutAnalysis,
                temperature=0.3,
                safety_settings=safety_settings
            )
        )
        
        logger.info("Resposta recebida com sucesso da API do Gemini.")
        
        if response.text is None:
            # Captura detalhes do motivo do bloqueio ou falha
            finish_reason = "Desconhecido"
            safety_ratings = []
            if response.candidates:
                candidate = response.candidates[0]
                finish_reason = getattr(candidate, 'finish_reason', 'Desconhecido')
                safety_ratings = [
                    {
                        "category": getattr(rating, "category", "N/A"),
                        "probability": getattr(rating, "probability", "N/A"),
                        "blocked": getattr(rating, "blocked", False)
                    }
                    for rating in getattr(candidate, 'safety_ratings', [])
                ]
            
            logger.error(f"Erro: O Gemini retornou uma resposta vazia (None).")
            logger.error(f"finish_reason: {finish_reason}")
            logger.error(f"safety_ratings: {safety_ratings}")
            
            raise ValueError(
                f"A API do Gemini retornou uma resposta vazia (sem texto). "
                f"Isso geralmente acontece se o conteúdo do vídeo for bloqueado pelos filtros de segurança. "
                f"Razão de término: {finish_reason}."
            )

        result = json.loads(response.text)
        logger.info(f"Análise de múltiplos cortes gerada: {result}")
        return result
        
    finally:
        # Garante a limpeza do arquivo na API do Gemini em qualquer cenário (sucesso ou falha)
        try:
            logger.info(f"Limpando arquivo da API do Gemini: {audio_file.name}")
            client.files.delete(name=audio_file.name)
            logger.info("Arquivo removido da API do Gemini com sucesso.")
        except Exception as e:
            logger.error(f"Erro ao deletar arquivo temporário da API do Gemini: {e}")
