# Projeto: Gerador Automático de Cortes (Web/Serverless)

## 🎯 Objetivo do Projeto
Criar uma aplicação web leve e escalável que recebe a URL de um vídeo longo do YouTube e gera, de forma automática, um corte curto (Short/Reel) no formato vertical (9:16). O sistema foi arquitetado para ter custo zero de infraestrutura, utilizando as capacidades multimodais do Gemini (Google) e executando o processamento de mídia sob demanda, sem depender de uma GPU local.

## 🛠️ Stack Tecnológico
- **Backend:** Python 3.11+ com FastAPI.
- **Frontend:** HTML, CSS e JavaScript puros (Vanilla), servidos estaticamente pelo FastAPI para manter a leveza.
- **Extração de Mídia:** `yt-dlp` (para baixar áudio e trechos específicos de vídeo).
- **IA e Análise:** API do Google Gemini (`gemini-2.5-flash` ou superior) via SDK `@google/genai` (análise de áudio e extração de timestamps).
- **Edição de Vídeo:** `FFmpeg` orquestrado via `ffmpeg-python`.
- **Ambiente:** Docker (para garantir que o FFmpeg rode corretamente no deploy final).

## 🔄 Fluxo de Execução (O Pipeline)
Para poupar recursos de servidor, a aplicação deve estritamente seguir esta ordem:
1. **Input:** Receber a URL do YouTube via Frontend.
2. **Download de Áudio:** O `yt-dlp` baixa **apenas** a faixa de áudio (formato leve, ex: `.m4a` ou `.mp3`).
3. **Análise de IA:** O áudio é enviado para a API do Gemini. O modelo analisa o conteúdo e retorna as marcações de tempo (`start_time`, `end_time`) do momento mais engajador (30 a 60 segundos), além de um título. A resposta deve ser estritamente em JSON.
4. **Download de Trecho:** Com os timestamps, o `yt-dlp` baixa **apenas o trecho específico** do vídeo (usando a flag de download by range/sections), evitando baixar horas de vídeo.
5. **Crop e Renderização:** O `FFmpeg` recorta esse trecho para o formato vertical (9:16) através de um crop centralizado.
6. **Output:** O backend salva o vídeo e retorna a URL de download para o Frontend.

## 📁 Estrutura de Diretórios Esperada
```text
/
├── backend/
│   ├── main.py
│   ├── audio_extractor.py
│   ├── gemini_analyzer.py
│   └── video_editor.py
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
├── temp/                # Diretório para arquivos temporários (ignorado no git)
├── Dockerfile
├── requirements.txt
└── plano_projeto.md     # Este arquivo

egras de Ouro (Constraints para o Agente)
NÃO baixe o vídeo inteiro em nenhuma hipótese. A extração visual só deve ocorrer na etapa 4 e estritamente no tempo delimitado pela IA.

FFmpeg obrigatório: Toda a manipulação de vídeo deve ser feita via ffmpeg.

Tratamento de Arquivos: Todo arquivo gerado na pasta /temp deve ser limpo/excluído ao final do processamento para não lotar o servidor.

Resiliência da IA: Configure o prompt do Gemini de forma robusta exigindo que o output seja um JSON válido. Exemplo de estrutura esperada: {"title": "Corte Épico", "start_time": 120, "end_time": 165}.

✅ Tarefas de Implementação (Checklist)
O Agente deve processar este documento e executar as tarefas abaixo sequencialmente:

[ ] Fase 1: Setup da Infraestrutura

[ ] Criar pastas base (backend, frontend, temp).

[ ] Criar requirements.txt com as dependências (fastapi, uvicorn, yt-dlp, google-genai, ffmpeg-python).

[ ] Criar Dockerfile usando uma imagem leve do Python, garantindo a instalação do pacote ffmpeg via apt-get.

[ ] Fase 2: Módulos Core (Backend)

[ ] Implementar audio_extractor.py (Função para baixar apenas o áudio).

[ ] Implementar gemini_analyzer.py (Upload do áudio, prompt do sistema e retorno do JSON).

[ ] Implementar video_editor.py (Download do trecho de vídeo e crop via FFmpeg para 9:16).

[ ] Fase 3: Orquestração (API)

[ ] Criar main.py com o FastAPI, conectando todos os módulos da Fase 2 de forma sequencial.

[ ] Configurar o FastAPI para servir a pasta frontend como arquivos estáticos.

[ ] Fase 4: Interface do Usuário (Frontend)

[ ] Construir a interface visual simples em index.html e style.css.

[ ] Escrever o script.js para enviar a URL para a API, exibir feedback de carregamento (loading) e disponibilizar o botão de download do vídeo final.