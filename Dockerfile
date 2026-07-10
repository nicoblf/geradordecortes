FROM python:3.11-slim

# Install ffmpeg, curl, unzip, system dependencies and fonts for subtitles
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    unzip \
    fontconfig \
    fonts-liberation \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && fc-cache -fv

# Install Deno (recommended JS runtime for yt-dlp EJS solver)
RUN curl -fsSL https://deno.land/install.sh | sh
ENV DENO_INSTALL="/root/.deno"
ENV PATH="$DENO_INSTALL/bin:$PATH"
# Link Deno to /usr/bin/deno so it's always in the global system PATH
RUN ln -s /root/.deno/bin/deno /usr/bin/deno

WORKDIR /app

# Copy requirements and install python packages
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project source code
COPY backend/ ./backend/
COPY frontend/ ./frontend/

# Create temp directory
RUN mkdir -p /app/temp

# Expose FastAPI port
EXPOSE 8000

# Command to run the application
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
