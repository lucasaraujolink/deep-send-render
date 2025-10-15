#!/bin/bash

# Função para verificar conexão com PostgreSQL
check_postgres() {
    echo "🔍 Verificando conexão com PostgreSQL..."
    
    # Extrair dados da URL
    DB_URL=${DATABASE_URL}
    if [[ $DB_URL =~ postgresql://([^:]+):([^@]+)@([^:]+):([^/]+)/(.+) ]]; then
        DB_USER="${BASH_REMATCH[1]}"
        DB_PASS="${BASH_REMATCH[2]}"
        DB_HOST="${BASH_REMATCH[3]}"
        DB_PORT="${BASH_REMATCH[4]}"
        DB_NAME="${BASH_REMATCH[5]}"
        
        # Tentar conectar
        if PGPASSWORD=$DB_PASS psql -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -c "SELECT 1;" &>/dev/null; then
            echo "✅ PostgreSQL conectado com sucesso!"
            return 0
        else
            echo "❌ Falha na conexão com PostgreSQL"
            return 1
        fi
    else
        echo "❌ URL do PostgreSQL inválida"
        return 1
    fi
}

# Criar/migrar database
echo "📦 Inicializando database..."
cd /app
python -c "
import os
from app import app, db
from config import Config

with app.app_context():
    try:
        # Verificar se estamos usando PostgreSQL
        if 'postgresql' in app.config['SQLALCHEMY_DATABASE_URI']:
            print('🚀 Usando PostgreSQL do Render...')
        else:
            print('💾 Usando SQLite local...')
            
        # Criar tabelas
        db.create_all()
        print('✅ Database inicializado com sucesso!')
        
    except Exception as e:
        print(f'❌ Erro ao inicializar database: {e}')
        exit(1)
"

# Verificar PostgreSQL se estiver disponível
if [ ! -z "$DATABASE_URL" ]; then
    check_postgres
fi

# Iniciar servidor WhatsApp em background
echo "🔧 Iniciando servidor WhatsApp..."
cd /app/whatsapp-server
node robo.js &

# Aguardar inicialização do WhatsApp
echo "⏳ Aguardando inicialização do WhatsApp (20 segundos)..."
sleep 20

# Iniciar aplicação Flask
echo "🚀 Iniciando aplicação Flask..."
cd /app

# Usar Gunicorn para produção (recomendado)
if [ -z "$DEVELOPMENT" ]; then
    echo "🏭 Modo PRODUÇÃO: Iniciando com Gunicorn..."
    gunicorn -w 4 -b 0.0.0.0:5000 app:app
else
    echo "🔬 Modo DESENVOLVIMENTO: Iniciando com Flask..."
    python app.py
fi