FROM node:18-alpine AS whatsapp-builder

WORKDIR /app/whatsapp-server
COPY whatsapp-server/package*.json ./
RUN npm install
COPY whatsapp-server/ ./

FROM python:3.11-slim

# Instalar dependências do sistema + PostgreSQL client
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    software-properties-common \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copiar e instalar dependências do WhatsApp
COPY --from=whatsapp-builder /app/whatsapp-server ./whatsapp-server

# Copiar e instalar dependências Python
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copiar código da aplicação
COPY . .

# Criar diretórios necessários
RUN mkdir -p uploads static/files __pycache__

# Expor portas
EXPOSE 5000 3000

# Script de inicialização
COPY start_servers.sh .
RUN chmod +x start_servers.sh

CMD ["./start_servers.sh"]