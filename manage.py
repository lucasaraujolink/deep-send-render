# manage.py
from flask.cli import FlaskGroup
from flask_migrate import Migrate
from app import app, db  # importa seu app e db do app.py

# Inicializa o Migrate com o app e o db
migrate = Migrate(app, db)

# Cria o CLI do Flask
cli = FlaskGroup(app)

if __name__ == '__main__':
    cli()
