import os
import logging
import yt_dlp

logger = logging.getLogger(__name__)

def get_cookies_path() -> str | None:
    """
    Checks for a cookies.txt file in the temp directory (mapped in Docker) or in the root (case-insensitive).
    """
    # Verifica primeiro na pasta temp (que é montada dinamicamente via volume no Docker)
    temp_dir = os.path.abspath("temp")
    if os.path.exists(temp_dir):
        for filename in os.listdir(temp_dir):
            if filename.lower() == "cookies.txt":
                return os.path.join(temp_dir, filename)
    
    # Verifica na raiz do app
    root_dir = os.path.abspath(".")
    if os.path.exists(root_dir):
        for filename in os.listdir(root_dir):
            if filename.lower() == "cookies.txt":
                return os.path.join(root_dir, filename)
    return None

def apply_cookies_to_opts(ydl_opts: dict) -> dict:
    """
    Checks for cookies.txt and adds it to ydl_opts.
    If cookies.txt is not found, and we are not running in a Docker container,
    tries to load cookies from common browsers (Chrome, Edge, Firefox, Brave, Opera, Vivaldi).
    """
    cookies_path = get_cookies_path()
    if cookies_path:
        import shutil
        import uuid
        temp_dir = os.path.dirname(cookies_path)
        temp_cookies_path = os.path.join(temp_dir, f"cookies_run_{uuid.uuid4().hex[:8]}.txt")
        try:
            shutil.copy2(cookies_path, temp_cookies_path)
            logger.info(f"Copiado cookies.txt para execução temporária: {temp_cookies_path}")
            ydl_opts['cookiefile'] = temp_cookies_path
        except Exception as e:
            logger.error(f"Erro ao copiar cookies para execução: {e}")
            ydl_opts['cookiefile'] = cookies_path
        return ydl_opts

    # Se não há cookies.txt e não estamos rodando no Docker (geralmente local),
    # tentamos usar os cookies do navegador.
    # No Docker, o arquivo /.dockerenv geralmente existe.
    if not os.path.exists('/.dockerenv'):
        browsers_to_try = ['chrome', 'firefox', 'edge', 'brave', 'opera', 'vivaldi', 'safari']
        for browser in browsers_to_try:
            try:
                logger.info(f"Tentando detectar cookies do navegador: {browser}")
                test_opts = {
                    'cookiesfrombrowser': browser,
                    'quiet': True,
                    'no_warnings': True,
                }
                # Apenas testamos se o yt-dlp consegue inicializar sem levantar exceção
                with yt_dlp.YoutubeDL(test_opts) as ydl:
                    pass
                logger.info(f"Cookies do navegador '{browser}' configurados com sucesso como fallback.")
                ydl_opts['cookiesfrombrowser'] = browser
                return ydl_opts
            except Exception as e:
                # Falha esperada se o navegador não estiver instalado ou não puder ser lido
                logger.debug(f"Não foi possível obter cookies do navegador {browser}: {e}")
                
    logger.warning("Nenhum arquivo cookies.txt encontrado e nenhum cookie de navegador pôde ser carregado. O download pode falhar em vídeos com restrição de idade.")
    return ydl_opts
