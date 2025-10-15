import os
from dotenv import load_dotenv

basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(basedir, '.env'))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'secret-key-aqui'
    
    # USAR POSTGRESQL DO RENDER (corrigindo a URL se necessário)
    database_url = os.environ.get('DATABASE_URL', '')
    if database_url and database_url.startswith('postgresql://'):
        SQLALCHEMY_DATABASE_URI = database_url
    elif database_url and database_url.startswith('postgres://'):
        # Corrigir formato antigo do PostgreSQL
        SQLALCHEMY_DATABASE_URI = database_url.replace('postgres://', 'postgresql://')
    else:
        # Fallback para SQLite local (desenvolvimento)
        db_path = os.path.join(basedir, "database.db")
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
    
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(basedir, 'uploads')

    EMAIL_USER = os.environ.get('EMAIL_USER')
    EMAIL_PASS = os.environ.get('EMAIL_PASS')
    WHATSAPP_API_KEY = os.environ.get('WHATSAPP_API_KEY')