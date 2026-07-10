import os
import time
import uuid
import logging
import traceback
import shutil
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# Importando módulos core
from backend.audio_extractor import extract_audio
from backend.gemini_analyzer import analyze_audio
from backend.video_editor import create_vertical_cut

# Configuração de logs
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("main")

app = FastAPI(title="Gerador Automático de Cortes")

# Habilitando CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

TEMP_DIR = os.path.abspath("temp")
os.makedirs(TEMP_DIR, exist_ok=True)

# Banco de dados de status em memória
JOBS = {}

class GenerateRequest(BaseModel):
    url: str
    num_cuts: int = 1
    duration: str = "auto"
    layout: str = "vertical"
    webcam_position: str = "top_left"

def clean_temp_directory(age_minutes: int = 0):
    """
    Cleans temporary files in the temp directory.
    If age_minutes > 0, only files older than age_minutes are deleted.
    """
    logger.info(f"Limpando diretório temporário (idade mínima: {age_minutes} min)...")
    now = time.time()
    for filename in os.listdir(TEMP_DIR):
        file_path = os.path.join(TEMP_DIR, filename)
        # Mantém o arquivo .gitkeep e cookies.txt (case-insensitive)
        if filename.lower() in [".gitkeep", "cookies.txt"]:
            continue
        try:
            # Verifica idade do arquivo se solicitado
            if age_minutes > 0:
                file_modified = os.path.getmtime(file_path)
                age = (now - file_modified) / 60.0
                if age < age_minutes:
                    continue  # Arquivo recente, mantém no disco
                    
            if os.path.isfile(file_path) or os.path.islink(file_path):
                os.unlink(file_path)
            elif os.path.isdir(file_path):
                shutil.rmtree(file_path)
            logger.info(f"Removido arquivo temporário: {filename}")
        except Exception as e:
            logger.error(f"Falha ao deletar {file_path}. Motivo: {e}")

@app.on_event("startup")
def startup_event():
    # Limpeza total na inicialização
    clean_temp_directory(0)

def remove_file(path: str):
    """
    Safely removes a file from the local filesystem.
    """
    if os.path.exists(path):
        try:
            os.remove(path)
            logger.info(f"Arquivo removido com sucesso: {path}")
        except Exception as e:
            logger.error(f"Erro ao remover arquivo {path}: {e}")

def process_video_job(job_id: str, url: str, num_cuts: int, duration_opt: str, layout: str = "vertical", webcam_position: str = "top_left"):
    """
    Background pipeline to process the video step-by-step.
    """
    audio_path = None
    
    try:
        # Passo 1: Extrair Áudio
        JOBS[job_id] = {
            "status": "Extraindo áudio do vídeo do YouTube...",
            "progress": 20,
            "cuts": [],
            "error": None
        }
        logger.info(f"[{job_id}] Passo 1: Extraindo áudio...")
        audio_path = extract_audio(url, TEMP_DIR)
        
        # Passo 2: Analisar áudio com Gemini
        JOBS[job_id] = {
            "status": "Enviando áudio para análise de IA (Gemini-2.5)...",
            "progress": 45,
            "cuts": [],
            "error": None
        }
        logger.info(f"[{job_id}] Passo 2: Analisando áudio com Gemini...")
        analysis = analyze_audio(audio_path, num_cuts, duration_opt)
        
        cuts_data = analysis.get("cuts", [])
        total_cuts = len(cuts_data)
        
        if total_cuts == 0:
            raise ValueError("O Gemini não sugeriu nenhum trecho engajador no áudio fornecido.")
            
        processed_cuts = []
        
        # Passo 3: Baixar trecho e fazer o Crop 9:16 para cada corte
        for index, cut in enumerate(cuts_data):
            start_time = cut["start_time"]
            end_time = cut["end_time"]
            
            # Validação e Correção de Duração (Safeguard)
            target_dur = 60.0 if duration_opt == "60" else (30.0 if duration_opt == "30" else 45.0)
            current_dur = end_time - start_time
            if current_dur < (target_dur * 0.75):
                logger.warning(f"[{job_id}] Corte {index+1} retornado pelo Gemini é muito curto ({current_dur}s). Forçando expansão para {target_dur}s.")
                end_time = start_time + target_dur
                
            title = cut["title"]
            justification = cut["justification"]
            
            output_video_path = os.path.join(TEMP_DIR, f"{job_id}_{index}.mp4")
            
            # Atualiza progresso proporcionalmente ao corte que está sendo processado
            progress_val = 50 + int((index / total_cuts) * 45)
            JOBS[job_id] = {
                "status": f"Processando corte {index + 1} de {total_cuts} ({int(start_time)}s - {int(end_time)}s)...",
                "progress": progress_val,
                "cuts": processed_cuts,
                "error": None
            }
            
            logger.info(f"[{job_id}] Passo 3.{index+1}: Renderizando vídeo {index+1}/{total_cuts} de {start_time}s até {end_time}s...")
            create_vertical_cut(url, start_time, end_time, output_video_path, subtitles=cut.get("subtitles"), layout=layout, webcam_position=webcam_position)
            
            # Adiciona o corte concluído à lista
            processed_cuts.append({
                "index": index,
                "title": title,
                "justification": justification,
                "start_time": start_time,
                "end_time": end_time
            })
        
        # Concluído
        JOBS[job_id] = {
            "status": "Concluído",
            "progress": 100,
            "cuts": processed_cuts,
            "error": None
        }
        logger.info(f"[{job_id}] Pipeline finalizado com sucesso! total de {total_cuts} cortes gerados.")
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"[{job_id}] Erro no processamento: {error_msg}")
        logger.error(traceback.format_exc())
        JOBS[job_id] = {
            "status": "Erro no processamento",
            "progress": 0,
            "cuts": [],
            "error": error_msg
        }
    finally:
        # Garante a limpeza do arquivo de áudio temporário imediatamente
        if audio_path and os.path.exists(audio_path):
            remove_file(audio_path)

@app.post("/api/generate")
def generate_cut(request: GenerateRequest, background_tasks: BackgroundTasks):
    """
    Starts the video generation job in the background and returns a job ID.
    """
    if not request.url:
        raise HTTPException(status_code=400, detail="A URL do YouTube é obrigatória.")
    
    # Valida parâmetros
    num_cuts = max(1, min(5, request.num_cuts)) # Limita entre 1 e 5
    duration = request.duration if request.duration in ["30", "60", "auto"] else "auto"
    layout = request.layout if request.layout in ["vertical", "split"] else "vertical"
    webcam_position = request.webcam_position if request.webcam_position in ["top_left", "top_right", "bottom_left", "bottom_right"] else "top_left"
    
    job_id = str(uuid.uuid4())
    JOBS[job_id] = {
        "status": "Iniciando tarefa...",
        "progress": 5,
        "cuts": [],
        "error": None
    }
    
    logger.info(f"Iniciando Job {job_id} para URL: {request.url} (num_cuts={num_cuts}, duration={duration}, layout={layout}, webcam_position={webcam_position})")
    background_tasks.add_task(process_video_job, job_id, request.url, num_cuts, duration, layout, webcam_position)
    
    # Executa a limpeza de arquivos temporários com mais de 30 minutos em segundo plano
    background_tasks.add_task(clean_temp_directory, 30)
    
    return {"job_id": job_id}

@app.get("/api/status/{job_id}")
def get_job_status(job_id: str):
    """
    Returns the current status of the specified job.
    """
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job não encontrado.")
    return JOBS[job_id]

@app.get("/api/download/{job_id}/{cut_index}")
def download_cut(job_id: str, cut_index: int, background_tasks: BackgroundTasks):
    """
    Downloads the specific processed video cut and schedules its deletion from the server disk.
    """
    video_path = os.path.join(TEMP_DIR, f"{job_id}_{cut_index}.mp4")
    if not os.path.exists(video_path):
         raise HTTPException(status_code=404, detail="Corte não encontrado ou já baixado.")
    
    job_info = JOBS.get(job_id, {})
    cuts = job_info.get("cuts", [])
    
    # Busca metadados do corte para nomear o arquivo
    title = "corte_vertical"
    for cut in cuts:
        if cut.get("index") == cut_index:
            title = cut.get("title", "corte_vertical")
            break
            
    # Sanitiza o título para o nome do arquivo de download
    clean_title = "".join(c for c in title if c.isalnum() or c in (' ', '_', '-')).strip()
    filename = f"{clean_title or 'corte_vertical'}_{cut_index+1}.mp4"
    
    logger.info(f"Enviando arquivo {video_path} para download...")
    return FileResponse(
        path=video_path,
        media_type="video/mp4",
        filename=filename
    )

# Servir os arquivos estáticos do frontend (esta rota deve ficar por último)
# Permite carregar index.html em /
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
