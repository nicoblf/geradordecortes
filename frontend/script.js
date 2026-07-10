document.addEventListener('DOMContentLoaded', () => {
    const generatorForm = document.getElementById('generator-form');
    const youtubeUrlInput = document.getElementById('youtube-url');
    const numCutsSelect = document.getElementById('num-cuts');
    const cutDurationSelect = document.getElementById('cut-duration');
    const cutLayoutSelect = document.getElementById('cut-layout');
    const webcamPositionSelect = document.getElementById('webcam-position');
    const webcamPositionWrapper = document.getElementById('webcam-position-wrapper');
    
    // Mostra/oculta a seleção de posição da webcam com base no layout
    cutLayoutSelect.addEventListener('change', () => {
        if (cutLayoutSelect.value === 'split') {
            webcamPositionWrapper.classList.remove('hidden');
        } else {
            webcamPositionWrapper.classList.add('hidden');
        }
    });
    
    // Seções principais
    const inputSection = document.getElementById('input-section');
    const progressSection = document.getElementById('progress-section');
    const resultSection = document.getElementById('result-section');
    
    // Elementos de status e progresso
    const statusMessage = document.getElementById('status-message');
    const progressFill = document.getElementById('progress-fill');
    const progressPercentage = document.getElementById('progress-percentage');
    
    // Passos visuais
    const stepAudio = document.getElementById('step-audio');
    const stepGemini = document.getElementById('step-gemini');
    const stepFfmpeg = document.getElementById('step-ffmpeg');
    
    // Elementos do resultado
    const cutsTabsContainer = document.getElementById('cuts-tabs');
    const resultTitle = document.getElementById('result-title');
    const resultJustification = document.getElementById('result-justification');
    const resultUrl = document.getElementById('result-url');
    const videoPreview = document.getElementById('video-preview');
    const btnDownload = document.getElementById('btn-download');
    const btnRestart = document.getElementById('btn-restart');
    
    let pollInterval = null;
    let currentJobId = null;

    // Submete o formulário para criar um Job no backend com customização
    generatorForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const url = youtubeUrlInput.value.trim();
        const numCuts = parseInt(numCutsSelect.value, 10);
        const duration = cutDurationSelect.value;
        
        if (!url) return;
        
        // Transição de tela: esconde input, mostra progresso
        inputSection.classList.add('hidden');
        progressSection.classList.remove('hidden');
        resultSection.classList.add('hidden');
        
        resetProgressUI();
        
        try {
            statusMessage.textContent = 'Enviando URL para o servidor...';
            
            const response = await fetch('/api/generate', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ 
                    url,
                    num_cuts: numCuts,
                    duration: duration,
                    layout: cutLayoutSelect.value,
                    webcam_position: webcamPositionSelect.value
                })
            });
            
            if (!response.ok) {
                const errData = await response.json();
                throw new Error(errData.detail || 'Erro ao iniciar o processamento.');
            }
            
            const data = await response.json();
            currentJobId = data.job_id;
            
            // Inicia o polling de status
            startPolling(currentJobId, url);
            
        } catch (error) {
            showErrorState(error.message);
        }
    });

    // Inicia o polling a cada 2 segundos
    function startPolling(jobId, originalUrl) {
        if (pollInterval) clearInterval(pollInterval);
        
        pollInterval = setInterval(async () => {
            try {
                const response = await fetch(`/api/status/${jobId}`);
                if (!response.ok) {
                    throw new Error('Falha ao obter status do servidor.');
                }
                
                const job = await response.json();
                updateProgressUI(job);
                
                // Verifica conclusão
                if (job.status === 'Concluído') {
                    clearInterval(pollInterval);
                    showSuccessState(jobId, job, originalUrl);
                } 
                // Verifica erro
                else if (job.error || job.status === 'Erro no processamento') {
                    clearInterval(pollInterval);
                    throw new Error(job.error || 'Erro no pipeline do servidor.');
                }
                
            } catch (error) {
                clearInterval(pollInterval);
                showErrorState(error.message);
            }
        }, 2000);
    }

    // Atualiza a barra e a lista de passos conforme o progresso
    function updateProgressUI(job) {
        const percent = job.progress || 0;
        
        // Atualiza a barra de progresso e texto principal
        progressFill.style.width = `${percent}%`;
        progressPercentage.textContent = `${percent}%`;
        statusMessage.textContent = job.status || 'Processando...';
        
        // Regras para iluminar os passos baseado no progresso
        // Passo 1: Extraindo áudio (1% a 44%)
        if (percent >= 5 && percent < 45) {
            setActiveStep(stepAudio);
        } else if (percent >= 45) {
            setCompletedStep(stepAudio);
        }
        
        // Passo 2: Gemini Analyzer (45% a 49%)
        if (percent >= 45 && percent < 50) {
            setActiveStep(stepGemini);
        } else if (percent >= 50) {
            setCompletedStep(stepGemini);
        }
        
        // Passo 3: FFmpeg Crop (50% a 99%)
        if (percent >= 50 && percent < 100) {
            setActiveStep(stepFfmpeg);
        } else if (percent >= 100) {
            setCompletedStep(stepFfmpeg);
        }
    }

    function setActiveStep(element) {
        element.classList.add('active');
        element.classList.remove('completed');
    }

    function setCompletedStep(element) {
        element.classList.remove('active');
        element.classList.add('completed');
    }

    function resetProgressUI() {
        progressFill.style.width = '5%';
        progressPercentage.textContent = '5%';
        
        // Limpa classes de steps
        [stepAudio, stepGemini, stepFfmpeg].forEach(step => {
            step.classList.remove('active', 'completed');
        });
    }

    // Exibe a tela final de resultados com navegação por abas
    function showSuccessState(jobId, job, originalUrl) {
        progressSection.classList.add('hidden');
        resultSection.classList.remove('hidden');
        
        resultUrl.textContent = originalUrl;
        
        // Limpa abas anteriores
        cutsTabsContainer.innerHTML = '';
        
        const cuts = job.cuts || [];
        
        if (cuts.length === 0) {
            showErrorState("Nenhum corte foi gerado.");
            return;
        }

        // Cria botões das abas dinamicamente
        cuts.forEach((cut, index) => {
            const button = document.createElement('button');
            button.className = 'tab-button';
            button.innerHTML = `<i class="fa-solid fa-scissors"></i> Corte ${index + 1}`;
            
            button.addEventListener('click', () => {
                // Atualiza abas ativas
                document.querySelectorAll('.tab-button').forEach(btn => btn.classList.remove('active'));
                button.classList.add('active');
                
                // Carrega informações do corte
                loadCutData(jobId, cut);
            });
            
            cutsTabsContainer.appendChild(button);
        });

        // Seleciona a primeira aba por padrão
        cutsTabsContainer.firstElementChild.click();
    }

    // Atualiza o player e informações do corte específico selecionado
    function loadCutData(jobId, cut) {
        resultTitle.textContent = cut.title || `Corte ${cut.index + 1}`;
        resultJustification.textContent = cut.justification || '';
        
        const videoSourceUrl = `/api/download/${jobId}/${cut.index}`;
        
        // Carrega o vídeo selecionado no player
        videoPreview.pause();
        videoPreview.src = videoSourceUrl;
        videoPreview.load();
        
        // Atualiza link do botão de download correspondente
        btnDownload.href = videoSourceUrl;
    }

    // Exibe erros de forma elegante
    function showErrorState(message) {
        progressSection.classList.add('hidden');
        inputSection.classList.remove('hidden');
        
        alert(`Ocorreu um erro no processamento: ${message}`);
    }

    // Botão para reiniciar e fazer outro corte
    btnRestart.addEventListener('click', () => {
        // Pausa o player de vídeo
        videoPreview.pause();
        videoPreview.src = '';
        
        // Reseta visibilidade das seções
        resultSection.classList.add('hidden');
        inputSection.classList.remove('hidden');
        
        // Limpa o input do link e reseta campos
        youtubeUrlInput.value = '';
        cutLayoutSelect.value = 'vertical';
        webcamPositionSelect.value = 'top_left';
        webcamPositionWrapper.classList.add('hidden');
        currentJobId = null;
    });
});
