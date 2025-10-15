import os
from flask import Flask, session, render_template, request, redirect, url_for, flash, send_from_directory, jsonify
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename
import requests
from datetime import datetime, timedelta
import holidays
import pandas as pd
import calendar
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from config import Config
import urllib.parse
import time
import PyPDF2
import re
from collections import defaultdict
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
from flask_migrate import Migrate

WHATSAPP_SERVER_URL = os.environ.get('WHATSAPP_SERVER_URL', 'http://localhost:3000')


app = Flask(__name__)
app.config.from_object(Config)
db = SQLAlchemy(app)

migrate = Migrate(app, db)

# Modelos
# No arquivo app.py, adicione o novo modelo após a classe Arquivo
# Adicione este modelo após os outros modelos no app.py
class Tarefa(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(200), nullable=False)
    descricao = db.Column(db.Text)
    prioridade = db.Column(db.String(20), default='media')  # alta, media, baixa
    status = db.Column(db.String(20), default='pendente')  # pendente, em_andamento, concluida
    cor = db.Column(db.String(7), default='#007bff')  # Código hexadecimal da cor
    prazo = db.Column(db.DateTime)
    data_criacao = db.Column(db.DateTime, default=datetime.now)
    empresa_id = db.Column(db.Integer, db.ForeignKey('empresa.id'), nullable=True)
    empresa_mei_id = db.Column(db.Integer, db.ForeignKey('empresa_mei.id'), nullable=True)
    
    # NOVOS CAMPOS PARA RECORRÊNCIA
    recorrencia = db.Column(db.String(20), default='nenhuma')  # nenhuma, diaria, semanal, mensal, trimestral, semestral, anual
    dia_semana = db.Column(db.String(10), nullable=True)  # segunda, terca, quarta, quinta, sexta, sabado, domingo
    data_recorrencia = db.Column(db.DateTime, nullable=True)  # Data específica para recorrência (dia do mês)
    tarefa_original_id = db.Column(db.Integer, db.ForeignKey('tarefa.id'), nullable=True)  # ID da tarefa original
    proxima_recorrencia = db.Column(db.DateTime, nullable=True)  # Próxima data de recriação
    
    # Relacionamentos
    empresa = db.relationship('Empresa', backref='tarefas')
    empresa_mei = db.relationship('EmpresaMEI', backref='tarefas')
    tarefas_recorrentes = db.relationship('Tarefa', backref=db.backref('tarefa_original', remote_side=[id]))

    def __repr__(self):
        return f'Tarefa({self.titulo}, {self.status})'
    
class EmpresaMEI(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    cnpj = db.Column(db.String(18), unique=True, nullable=False)
    razao_social = db.Column(db.String(100), nullable=False)
    cpf = db.Column(db.String(14), nullable=False)
    codigo_acesso = db.Column(db.String(50), nullable=False)
    numero_parcelamento_sispar = db.Column(db.String(50), nullable=False)
    email = db.Column(db.String(100), nullable=False)
    whatsapp = db.Column(db.String(20), nullable=False)
    arquivos = db.relationship('ArquivoMEI', backref='empresa_mei', cascade='all, delete-orphan', lazy=True)

    def __repr__(self):
        return f'EmpresaMEI({self.cnpj}, {self.razao_social})'
    
class MensagemAgendada(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(100), nullable=False)
    mensagem = db.Column(db.Text, nullable=False)
    tipo_empresa = db.Column(db.String(10), nullable=False)  # 'normal' ou 'mei'
    enviar_email = db.Column(db.Boolean, default=True)
    enviar_whatsapp = db.Column(db.Boolean, default=False)
    data_proximo_envio = db.Column(db.DateTime, nullable=False)
    recorrencia = db.Column(db.String(20), nullable=False)  # 'mensal', 'trimestral', 'semestral', 'anual', 'unico'
    ativo = db.Column(db.Boolean, default=True)
    data_criacao = db.Column(db.DateTime, default=datetime.now)
    ultimo_envio = db.Column(db.DateTime, nullable=True)
    
    # NOVOS CAMPOS PARA SUPORTAR AGENDAMENTO DE DOCUMENTOS
    tipo_envio = db.Column(db.String(20), default='mensagem')  # 'mensagem' ou 'documentos'
    empresas_ids = db.Column(db.Text)  # IDs das empresas (para documentos)
    arquivos_ids = db.Column(db.Text)  # IDs dos arquivos (para documentos)
    assunto = db.Column(db.String(200))  # Assunto específico (para documentos)

    def __repr__(self):
        return f'MensagemAgendada({self.titulo}, {self.recorrencia})'  # CORREÇÃO AQUI
    
class ArquivoMEI(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    caminho = db.Column(db.String(200), nullable=False)
    competencia = db.Column(db.String(7), nullable=False)  # MM/YYYY
    vencimento = db.Column(db.String(10), nullable=False)  # DD/MM/YYYY
    categoria = db.Column(db.String(50), nullable=False)  # PGDAS, Parcelamento Convencional, Parcelamento União
    empresa_mei_id = db.Column(db.Integer, db.ForeignKey('empresa_mei.id'), nullable=False)
    enviado = db.Column(db.Boolean, default=False)

    def __repr__(self):
        return f'ArquivoMEI({self.nome}, {self.categoria})'

class Empresa(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    cpf_cnpj = db.Column(db.String(18), unique=True, nullable=False)  # Alterado de cnpj para cpf_cnpj
    tipo = db.Column(db.String(4), nullable=False)  # CPF ou CNPJ - NOVO CAMPO
    razao_social = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), nullable=False)
    whatsapp = db.Column(db.String(20), nullable=False)
    arquivos = db.relationship('Arquivo', backref='empresa', cascade='all, delete-orphan', lazy=True)

    def __repr__(self):
        return f'Empresa({self.cpf_cnpj}, {self.razao_social})'

class Arquivo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    caminho = db.Column(db.String(200), nullable=False)
    competencia = db.Column(db.String(7), nullable=False)  # MM/YYYY
    vencimento = db.Column(db.String(10), nullable=False)  # DD/MM/YYYY
    categoria = db.Column(db.String(50), nullable=False)
    empresa_id = db.Column(db.Integer, db.ForeignKey('empresa.id'), nullable=False)
    enviado = db.Column(db.Boolean, default=False)

    def __repr__(self):
        return f'Arquivo({self.nome}, {self.categoria})'

# Rotas
@app.route('/')
def dashboard():
    empresas = Empresa.query.all()
    empresas_mei = EmpresaMEI.query.all()  # Adicionar empresas MEI
    arquivos = Arquivo.query.order_by(Arquivo.id.desc()).limit(10).all()
    return render_template('dashboard.html', 
                         empresas=empresas, 
                         empresas_mei=empresas_mei,  # Passar para o template
                         arquivos=arquivos)
# Rotas para Empresa MEI

# Rotas para Tarefas Kanban
@app.route('/tarefa/cadastrar', methods=['GET', 'POST'])
def cadastrar_tarefa():
    if request.method == 'POST':
        try:
            titulo = request.form['titulo']
            descricao = request.form['descricao']
            prioridade = request.form['prioridade']
            cor = request.form['cor']
            prazo_str = request.form.get('prazo', '')
            recorrencia = request.form.get('recorrencia', 'nenhuma')
            dia_semana = request.form.get('dia_semana')
            data_recorrencia_str = request.form.get('data_recorrencia', '')
            
            # Obter listas de empresas selecionadas
            empresas_ids = request.form.getlist('empresas_ids')
            empresas_mei_ids = request.form.getlist('empresas_mei_ids')
            
            prazo = None
            if prazo_str:
                prazo = datetime.strptime(prazo_str, '%Y-%m-%d')
            
            data_recorrencia = None
            if data_recorrencia_str:
                data_recorrencia = datetime.strptime(data_recorrencia_str, '%Y-%m-%d')
            
            # Calcular próxima recorrência
            proxima_recorrencia = None
            if recorrencia != 'nenhuma':
                # Criar uma tarefa temporária para calcular a próxima recorrência
                tarefa_temp = Tarefa(
                    recorrencia=recorrencia,
                    dia_semana=dia_semana,
                    data_recorrencia=data_recorrencia
                )
                proxima_recorrencia = calcular_proxima_recorrencia(tarefa_temp)
            
            # Criar uma tarefa para cada empresa selecionada
            tarefas_criadas = 0
            
            # Criar tarefas para empresas normais
            for empresa_id in empresas_ids:
                if empresa_id:  # Verificar se não está vazio
                    tarefa = Tarefa(
                        titulo=titulo,
                        descricao=descricao,
                        prioridade=prioridade,
                        cor=cor,
                        prazo=prazo,
                        empresa_id=int(empresa_id),
                        empresa_mei_id=None,
                        recorrencia=recorrencia,
                        dia_semana=dia_semana,
                        data_recorrencia=data_recorrencia,
                        proxima_recorrencia=proxima_recorrencia
                    )
                    db.session.add(tarefa)
                    tarefas_criadas += 1
            
            # Criar tarefas para empresas MEI
            for empresa_mei_id in empresas_mei_ids:
                if empresa_mei_id:  # Verificar se não está vazio
                    tarefa = Tarefa(
                        titulo=titulo,
                        descricao=descricao,
                        prioridade=prioridade,
                        cor=cor,
                        prazo=prazo,
                        empresa_id=None,
                        empresa_mei_id=int(empresa_mei_id),
                        recorrencia=recorrencia,
                        dia_semana=dia_semana,
                        data_recorrencia=data_recorrencia,
                        proxima_recorrencia=proxima_recorrencia
                    )
                    db.session.add(tarefa)
                    tarefas_criadas += 1
            
            # Se nenhuma empresa foi selecionada, criar uma tarefa geral
            if not empresas_ids and not empresas_mei_ids:
                tarefa = Tarefa(
                    titulo=titulo,
                    descricao=descricao,
                    prioridade=prioridade,
                    cor=cor,
                    prazo=prazo,
                    empresa_id=None,
                    empresa_mei_id=None,
                    recorrencia=recorrencia,
                    dia_semana=dia_semana,
                    data_recorrencia=data_recorrencia,
                    proxima_recorrencia=proxima_recorrencia
                )
                db.session.add(tarefa)
                tarefas_criadas += 1
            
            db.session.commit()
            
            if tarefas_criadas > 1:
                flash(f'{tarefas_criadas} tarefas criadas com sucesso!', 'success')
            else:
                flash('Tarefa criada com sucesso!', 'success')
                
            return redirect(url_for('dashboard'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Erro ao criar tarefa(s): {str(e)}', 'danger')
    
    empresas = Empresa.query.all()
    empresas_mei = EmpresaMEI.query.all()
    return render_template('cadastro_tarefa.html', 
                         empresas=empresas, 
                         empresas_mei=empresas_mei)

@app.route('/tarefa/editar/<int:id>', methods=['GET', 'POST'])
def editar_tarefa(id):
    tarefa = Tarefa.query.get_or_404(id)
    
    if request.method == 'POST':
        try:
            tarefa.titulo = request.form['titulo']
            tarefa.descricao = request.form['descricao']
            tarefa.prioridade = request.form['prioridade']
            tarefa.cor = request.form['cor']
            tarefa.status = request.form['status']
            tarefa.recorrencia = request.form['recorrencia']
            tarefa.dia_semana = request.form.get('dia_semana')
            
            prazo_str = request.form.get('prazo', '')
            tarefa.prazo = datetime.strptime(prazo_str, '%Y-%m-%d').date() if prazo_str else None
            
            data_recorrencia_str = request.form.get('data_recorrencia', '')
            tarefa.data_recorrencia = datetime.strptime(data_recorrencia_str, '%Y-%m-%d').date() if data_recorrencia_str else None
            
            empresa_id = request.form.get('empresa_id', '') or None
            empresa_mei_id = request.form.get('empresa_mei_id', '') or None
            
            tarefa.empresa_id = empresa_id
            tarefa.empresa_mei_id = empresa_mei_id
            
            # Recalcular próxima recorrência se a recorrência foi alterada
            if tarefa.recorrencia != 'nenhuma':
                tarefa.proxima_recorrencia = calcular_proxima_recorrencia(tarefa)
            else:
                tarefa.proxima_recorrencia = None
            
            db.session.commit()
            flash('Tarefa atualizada com sucesso!', 'success')
            return redirect(url_for('dashboard'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Erro ao atualizar tarefa: {str(e)}', 'danger')
    
    empresas = Empresa.query.all()
    empresas_mei = EmpresaMEI.query.all()
    
    prazo_formatado = tarefa.prazo.strftime('%Y-%m-%d') if tarefa.prazo else ''
    data_recorrencia_formatada = tarefa.data_recorrencia.strftime('%Y-%m-%d') if tarefa.data_recorrencia else ''
    
    return render_template('editar_tarefa.html', 
                         tarefa=tarefa,
                         empresas=empresas,
                         empresas_mei=empresas_mei,
                         prazo_formatado=prazo_formatado,
                         data_recorrencia_formatada=data_recorrencia_formatada)

@app.route('/tarefa/excluir/<int:id>')
def excluir_tarefa(id):
    tarefa = Tarefa.query.get_or_404(id)
    
    try:
        db.session.delete(tarefa)
        db.session.commit()
        flash('Tarefa excluída com sucesso!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erro ao excluir tarefa: {str(e)}', 'danger')
    
    return redirect(url_for('dashboard'))

@app.route('/tarefa/atualizar_status/<int:id>', methods=['POST'])
def atualizar_status_tarefa(id):
    tarefa = Tarefa.query.get_or_404(id)
    
    try:
        novo_status = request.json.get('status')
        if novo_status in ['pendente', 'em_andamento', 'concluida']:
            tarefa.status = novo_status
            db.session.commit()
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': 'Status inválido'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/tarefas')
def api_tarefas():
    tarefas = Tarefa.query.order_by(Tarefa.prazo.asc()).all()
    
    tarefas_json = []
    for tarefa in tarefas:
        tarefa_data = {
            'id': tarefa.id,
            'titulo': tarefa.titulo,
            'descricao': tarefa.descricao,
            'prioridade': tarefa.prioridade,
            'status': tarefa.status,
            'cor': tarefa.cor,
            'prazo': tarefa.prazo.strftime('%d/%m/%Y %H:%M') if tarefa.prazo else None,
            'data_criacao': tarefa.data_criacao.strftime('%d/%m/%Y'),
            'empresa_nome': tarefa.empresa.razao_social if tarefa.empresa else (tarefa.empresa_mei.razao_social if tarefa.empresa_mei else 'Geral'),
            'empresa_id': tarefa.empresa_id,  # Adicionar ID da empresa normal
            'empresa_mei_id': tarefa.empresa_mei_id  # Adicionar ID da empresa MEI
        }
        tarefas_json.append(tarefa_data)
    
    return jsonify(tarefas_json)

@app.route('/empresas_mei')
def lista_empresas_mei():
    empresas = EmpresaMEI.query.all()
    return render_template('lista_empresas_mei.html', empresas=empresas)

@app.route('/empresa_mei/cadastrar', methods=['GET', 'POST'])
def cadastrar_empresa_mei():
    if request.method == 'POST':
        cnpj = request.form['cnpj']
        razao_social = request.form['razao_social']
        cpf = request.form['cpf']
        codigo_acesso = request.form['codigo_acesso']
        numero_parcelamento_sispar = request.form['numero_parcelamento_sispar']
        email = request.form['email']
        whatsapp = request.form['whatsapp']
        
        # Formatar CNPJ
        cnpj_limpo = cnpj.replace('.', '').replace('/', '').replace('-', '')
        cnpj_formatado = f'{cnpj_limpo[:2]}.{cnpj_limpo[2:5]}.{cnpj_limpo[5:8]}/{cnpj_limpo[8:12]}-{cnpj_limpo[12:]}'
        
        # Formatar CPF
        cpf_limpo = cpf.replace('.', '').replace('-', '')
        cpf_formatado = f'{cpf_limpo[:3]}.{cpf_limpo[3:6]}.{cpf_limpo[6:9]}-{cpf_limpo[9:]}'
        
        empresa_mei = EmpresaMEI(
            cnpj=cnpj_formatado,
            razao_social=razao_social,
            cpf=cpf_formatado,
            codigo_acesso=codigo_acesso,
            numero_parcelamento_sispar=numero_parcelamento_sispar,
            email=email,
            whatsapp=whatsapp
        )
        
        try:
            db.session.add(empresa_mei)
            db.session.commit()
            flash('Empresa MEI cadastrada com sucesso!', 'success')
            return redirect(url_for('lista_empresas_mei'))
        except IntegrityError:
            db.session.rollback()
            flash('Já existe uma empresa MEI com este CNPJ!', 'danger')
    
    return render_template('cadastro_empresa_mei.html')

@app.route('/mensagens_agendadas')
def lista_mensagens_agendadas():
    mensagens = MensagemAgendada.query.order_by(MensagemAgendada.data_proximo_envio).all()
    
    # Buscar todas as empresas para o template
    empresas_normal = Empresa.query.all()
    empresas_mei = EmpresaMEI.query.all()
    
    # Criar dicionários para busca rápida
    empresas_dict = {empresa.id: empresa for empresa in empresas_normal}
    empresas_mei_dict = {empresa.id: empresa for empresa in empresas_mei}
    
    return render_template('mensagens_agendadas.html', 
                         mensagens=mensagens,
                         empresas_normal=empresas_normal,
                         empresas_mei=empresas_mei,
                         empresas_dict=empresas_dict,
                         empresas_mei_dict=empresas_mei_dict,
                         now=datetime.now())

@app.route('/api/arquivos_agendados')
def api_arquivos_agendados():
    """Retorna IDs de arquivos que estão em agendamentos ativos"""
    try:
        # Buscar mensagens agendadas ativas do tipo documentos
        mensagens_ativas = MensagemAgendada.query.filter(
            MensagemAgendada.ativo == True,
            MensagemAgendada.tipo_envio == 'documentos',
            MensagemAgendada.arquivos_ids.isnot(None)
        ).all()
        
        arquivos_agendados = set()
        
        for mensagem in mensagens_ativas:
            if mensagem.arquivos_ids:
                try:
                    arquivos_ids = [int(id.strip()) for id in mensagem.arquivos_ids.split(',')]
                    arquivos_agendados.update(arquivos_ids)
                except ValueError:
                    continue
        
        return jsonify(list(arquivos_agendados))
    
    except Exception as e:
        print(f"Erro ao buscar arquivos agendados: {str(e)}")
        return jsonify([])
        
@app.route('/mensagem_agendada/cadastrar', methods=['GET', 'POST'])
def cadastrar_mensagem_agendada():
    if request.method == 'POST':
        try:
            titulo = request.form['titulo']
            mensagem_texto = request.form['mensagem']
            tipo_empresa = request.form['tipo_empresa']
            enviar_email = 'enviar_email' in request.form
            enviar_whatsapp = 'enviar_whatsapp' in request.form
            data_proximo_envio_str = request.form['data_proximo_envio']
            recorrencia = request.form['recorrencia']
            
            # Converter data string para objeto datetime
            data_proximo_envio = datetime.strptime(data_proximo_envio_str, '%Y-%m-%dT%H:%M')
            
            # Validar dados
            if not titulo or not mensagem_texto:
                flash('Título e mensagem são obrigatórios!', 'danger')
                return render_template('cadastro_mensagem_agendada.html')
            
            mensagem_agendada = MensagemAgendada(
                titulo=titulo,
                mensagem=mensagem_texto,
                tipo_empresa=tipo_empresa,
                enviar_email=enviar_email,
                enviar_whatsapp=enviar_whatsapp,
                data_proximo_envio=data_proximo_envio,
                recorrencia=recorrencia
            )
            
            db.session.add(mensagem_agendada)
            db.session.commit()
            
            flash('Mensagem agendada cadastrada com sucesso!', 'success')
            return redirect(url_for('lista_mensagens_agendadas'))
            
        except ValueError as e:
            db.session.rollback()
            flash('Formato de data inválido! Use o formato correto.', 'danger')
        except KeyError as e:
            db.session.rollback()
            flash(f'Campo obrigatório faltando: {e}', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Erro ao cadastrar mensagem agendada: {str(e)}', 'danger')
    
    # Buscar empresas para o template
    empresas_normal = Empresa.query.all()
    empresas_mei = EmpresaMEI.query.all()
    
    return render_template('cadastro_mensagem_agendada.html',
                         empresas_normal=empresas_normal,
                         empresas_mei=empresas_mei)

@app.route('/mensagem_agendada/editar/<int:id>', methods=['GET', 'POST'])
def editar_mensagem_agendada(id):
    mensagem = MensagemAgendada.query.get_or_404(id)
    
    if request.method == 'POST':
        try:
            mensagem.titulo = request.form['titulo']
            mensagem.mensagem = request.form['mensagem']
            mensagem.tipo_empresa = request.form['tipo_empresa']
            mensagem.enviar_email = 'enviar_email' in request.form
            mensagem.enviar_whatsapp = 'enviar_whatsapp' in request.form
            mensagem.data_proximo_envio = datetime.strptime(request.form['data_proximo_envio'], '%Y-%m-%dT%H:%M')
            mensagem.recorrencia = request.form['recorrencia']
            mensagem.ativo = 'ativo' in request.form
            
            db.session.commit()
            flash('Mensagem agendada atualizada com sucesso!', 'success')
            return redirect(url_for('lista_mensagens_agendadas'))
            
        except ValueError as e:
            db.session.rollback()
            flash('Formato de data inválido! Use o formato correto.', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Erro ao atualizar mensagem agendada: {str(e)}', 'danger')
    
    # Buscar empresas para seleção
    empresas_normal = Empresa.query.all()
    empresas_mei = EmpresaMEI.query.all()
    
    # Obter IDs das empresas selecionadas (se aplicável)
    empresas_selecionadas_ids = []  # Implementar lógica para obter IDs se necessário
    
    return render_template('editar_mensagem_agendada.html', 
                         mensagem=mensagem,
                         empresas_normal=empresas_normal,
                         empresas_mei=empresas_mei,
                         empresas_selecionadas_ids=empresas_selecionadas_ids,
                         data_formatada=mensagem.data_proximo_envio.strftime('%Y-%m-%dT%H:%M'))

@app.route('/mensagem_agendada/excluir/<int:id>')
def excluir_mensagem_agendada(id):
    mensagem = MensagemAgendada.query.get_or_404(id)
    
    try:
        db.session.delete(mensagem)
        db.session.commit()
        flash('Mensagem agendada excluída com sucesso!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erro ao excluir mensagem agendada: {str(e)}', 'danger')
    
    return redirect(url_for('lista_mensagens_agendadas'))

@app.route('/mensagem_agendada/enviar_agora/<int:id>')
def enviar_mensagem_agendada_agora(id):
    mensagem = MensagemAgendada.query.get_or_404(id)
    
    try:
        # Determinar quais empresas enviar
        if mensagem.tipo_empresa == 'normal':
            empresas = Empresa.query.all()
        else:
            empresas = EmpresaMEI.query.all()
        
        success = True
        total_empresas = len(empresas)
        enviados = 0
        
        for empresa in empresas:
            empresa_success = True
            
            if mensagem.enviar_email:
                if not enviar_mensagem_email(
                    destinatario=empresa.email,
                    mensagem=mensagem.mensagem,
                    assunto=mensagem.titulo,
                    empresa=empresa.razao_social
                ):
                    empresa_success = False
                    flash(f'Erro ao enviar e-mail para {empresa.razao_social}!', 'danger')
            
            if mensagem.enviar_whatsapp:
                whatsapp_result = enviar_mensagem_whatsapp_massa(
                    numero=empresa.whatsapp,
                    mensagem=mensagem.mensagem,
                    empresa=empresa.razao_social
                )
                
                if not whatsapp_result:
                    empresa_success = False
                    flash(f'Erro ao enviar WhatsApp para {empresa.whatsapp}!', 'danger')
            
            if empresa_success:
                enviados += 1
        
        if enviados > 0:
            # Atualizar data do próximo envio se for recorrente
            if mensagem.recorrencia != 'unico':
                mensagem.data_proximo_envio = calcular_proximo_envio(datetime.now(), mensagem.recorrencia)
                db.session.commit()
            
            flash(f'Mensagem enviada com sucesso para {enviados} de {total_empresas} empresas!', 'success')
        else:
            flash('Nenhuma mensagem foi enviada. Verifique os logs.', 'warning')
        
    except Exception as e:
        flash(f'Erro ao enviar mensagem: {str(e)}', 'danger')
    
    return redirect(url_for('lista_mensagens_agendadas'))


def calcular_proxima_recorrencia(tarefa):
    """Calcula a próxima data de recorrência baseado na configuração da tarefa"""
    agora = datetime.now()
    
    if tarefa.recorrencia == 'diaria':
        return agora + timedelta(days=1)
    
    elif tarefa.recorrencia == 'semanal':
        # Encontrar próximo dia da semana
        dias_semana = {
            'segunda': 0, 'terca': 1, 'quarta': 2, 
            'quinta': 3, 'sexta': 4, 'sabado': 5, 'domingo': 6
        }
        dia_alvo = dias_semana.get(tarefa.dia_semana, 0)
        dia_atual = agora.weekday()
        
        dias_para_adicionar = (dia_alvo - dia_atual) % 7
        if dias_para_adicionar == 0:  # Se hoje é o dia, vai para próxima semana
            dias_para_adicionar = 7
            
        return agora + timedelta(days=dias_para_adicionar)
    
    elif tarefa.recorrencia == 'mensal':
        if tarefa.data_recorrencia:
            # Usar o dia do mês da data de recorrência
            dia_mes = tarefa.data_recorrencia.day
            proximo_mes = agora.replace(day=1) + timedelta(days=32)
            proximo_mes = proximo_mes.replace(day=1)  # Primeiro dia do próximo mês
            
            try:
                return proximo_mes.replace(day=dia_mes)
            except ValueError:
                # Se o dia não existe no mês (ex: 31 em fevereiro), usar último dia
                return proximo_mes.replace(day=1) - timedelta(days=1)
    
    elif tarefa.recorrencia == 'trimestral':
        return agora + timedelta(days=90)
    
    elif tarefa.recorrencia == 'semestral':
        return agora + timedelta(days=180)
    
    elif tarefa.recorrencia == 'anual':
        return agora.replace(year=agora.year + 1)
    
    return None

def criar_tarefa_recorrente(tarefa_original):
    """Cria uma nova tarefa baseada na tarefa recorrente original"""
    nova_tarefa = Tarefa(
        titulo=tarefa_original.titulo,
        descricao=tarefa_original.descricao,
        prioridade=tarefa_original.prioridade,
        status='pendente',  # Sempre começa como pendente
        cor=tarefa_original.cor,
        prazo=None,  # O prazo será calculado baseado na nova data
        empresa_id=tarefa_original.empresa_id,
        empresa_mei_id=tarefa_original.empresa_mei_id,
        recorrencia=tarefa_original.recorrencia,
        dia_semana=tarefa_original.dia_semana,
        data_recorrencia=tarefa_original.data_recorrencia,
        tarefa_original_id=tarefa_original.id,
        proxima_recorrencia=calcular_proxima_recorrencia(tarefa_original)
    )
    
    # Calcular novo prazo se existir um prazo original
    if tarefa_original.prazo and tarefa_original.data_criacao:
        diferenca_dias = (tarefa_original.prazo - tarefa_original.data_criacao).days
        nova_tarefa.prazo = datetime.now() + timedelta(days=diferenca_dias)
    
    return nova_tarefa

def verificar_tarefas_recorrentes():
    """Verifica e cria tarefas recorrentes que estão vencidas"""
    with app.app_context():
        try:
            agora = datetime.now()
            print(f"⏰ Verificando tarefas recorrentes em: {agora}")
            
            # Buscar tarefas recorrentes onde a próxima recorrência é <= agora
            tarefas_recorrentes = Tarefa.query.filter(
                Tarefa.recorrencia != 'nenhuma',
                Tarefa.proxima_recorrencia <= agora,
                Tarefa.status != 'concluida'  # Não criar a partir de tarefas concluídas
            ).all()
            
            print(f"📋 Encontradas {len(tarefas_recorrentes)} tarefas recorrentes para processar")
            
            for tarefa in tarefas_recorrentes:
                try:
                    print(f"🔄 Criando tarefa recorrente: {tarefa.titulo}")
                    
                    # Criar nova tarefa
                    nova_tarefa = criar_tarefa_recorrente(tarefa)
                    db.session.add(nova_tarefa)
                    
                    # Atualizar próxima recorrência da tarefa original
                    tarefa.proxima_recorrencia = calcular_proxima_recorrencia(tarefa)
                    
                    db.session.commit()
                    print(f"✅ Nova tarefa criada: {nova_tarefa.titulo}")
                    print(f"   Próxima recorrência: {tarefa.proxima_recorrencia}")
                    
                except Exception as e:
                    print(f"❌ Erro ao criar tarefa recorrente {tarefa.id}: {str(e)}")
                    db.session.rollback()
                    continue
                    
            if len(tarefas_recorrentes) == 0:
                print("📭 Nenhuma tarefa recorrente para processar")
                
        except Exception as e:
            print(f"❌ Erro geral na verificação de tarefas recorrentes: {str(e)}")


def enviar_mensagem_agendada_documentos(mensagem):
    """Envia mensagens agendadas do tipo documentos"""
    try:
        print(f"📎 Iniciando envio de documentos agendados: {mensagem.titulo}")
        
        # Obter empresas (pode ser múltiplas empresas)
        empresas_ids = [int(id.strip()) for id in mensagem.empresas_ids.split(',')] if mensagem.empresas_ids else []
        
        if not empresas_ids:
            print("❌ Erro: Nenhuma empresa definida para o agendamento de documentos")
            return False
        
        # Obter arquivos
        arquivos_ids = [int(id.strip()) for id in mensagem.arquivos_ids.split(',')] if mensagem.arquivos_ids else []
        arquivos = Arquivo.query.filter(Arquivo.id.in_(arquivos_ids)).all()
        
        if not arquivos:
            print("❌ Erro: Nenhum arquivo encontrado para o agendamento")
            return False
        
        print(f"   Empresas: {len(empresas_ids)}, Arquivos: {len(arquivos)}")
        
        success_count = 0
        total_empresas = len(empresas_ids)
        
        for empresa_id in empresas_ids:
            try:
                empresa = Empresa.query.get(empresa_id)
                if not empresa:
                    print(f"❌ Empresa {empresa_id} não encontrada")
                    continue
                
                print(f"   📧 Processando empresa: {empresa.razao_social}")
                empresa_success = True
                
                # Filtrar arquivos desta empresa
                arquivos_empresa = [arq for arq in arquivos if arq.empresa_id == empresa_id]
                
                if not arquivos_empresa:
                    print(f"   ⚠️ Nenhum arquivo encontrado para a empresa {empresa.razao_social}")
                    continue
                
                if mensagem.enviar_email:
                    print(f"   📤 Enviando e-mail para {empresa.email}")
                    if not enviar_por_email(
                        destinatario=empresa.email,
                        mensagem=mensagem.mensagem,
                        arquivos=arquivos_empresa,
                        assunto_personalizado=mensagem.assunto or mensagem.titulo,
                        competencia=""
                    ):
                        empresa_success = False
                        print(f'❌ Erro ao enviar e-mail para {empresa.razao_social}!')
                
                if mensagem.enviar_whatsapp:
                    print(f"   💬 Enviando WhatsApp para {empresa.whatsapp}")
                    whatsapp_result = enviar_por_whatsapp(empresa.whatsapp, mensagem.mensagem, arquivos_empresa)
                    if not whatsapp_result.get('success', False):
                        empresa_success = False
                        print(f'❌ Erro ao enviar WhatsApp para {empresa.whatsapp}!')
                
                if empresa_success:
                    success_count += 1
                    # Marcar arquivos como enviados
                    for arquivo in arquivos_empresa:
                        arquivo.enviado = True
                    print(f"   ✅ Documentos enviados com sucesso para {empresa.razao_social}")
                else:
                    print(f"   ❌ Falha no envio para {empresa.razao_social}")
                    
            except Exception as e:
                print(f"❌ Erro ao processar empresa {empresa_id}: {str(e)}")
                continue
        
        # Atualizar último envio
        mensagem.ultimo_envio = datetime.now()
        
        print(f"📊 Resumo: {success_count} de {total_empresas} empresas processadas com sucesso")
        return success_count > 0
            
    except Exception as e:
        print(f"❌ Erro ao enviar mensagem agendada de documentos: {str(e)}")
        import traceback
        traceback.print_exc()
        return False
    
def enviar_mensagem_agendada_simples(mensagem):
    """Envia mensagens agendadas do tipo simples (sem documentos)"""
    try:
        print(f"📧 Enviando mensagem simples: {mensagem.titulo}")
        
        # Determinar quais empresas enviar
        if mensagem.tipo_empresa == 'normal':
            empresas = Empresa.query.all()
        else:
            empresas = EmpresaMEI.query.all()
        
        success = True
        total_empresas = len(empresas)
        enviados = 0
        
        for empresa in empresas:
            empresa_success = True
            
            if mensagem.enviar_email:
                if not enviar_mensagem_email(
                    destinatario=empresa.email,
                    mensagem=mensagem.mensagem,
                    assunto=mensagem.titulo,
                    empresa=empresa.razao_social
                ):
                    empresa_success = False
                    print(f'❌ Erro ao enviar e-mail para {empresa.razao_social}!')
            
            if mensagem.enviar_whatsapp:
                whatsapp_result = enviar_mensagem_whatsapp_massa(
                    numero=empresa.whatsapp,
                    mensagem=mensagem.mensagem,
                    empresa=empresa.razao_social
                )
                
                if not whatsapp_result:
                    empresa_success = False
                    print(f'❌ Erro ao enviar WhatsApp para {empresa.whatsapp}!')
            
            if empresa_success:
                enviados += 1
        
        # Atualizar último envio
        mensagem.ultimo_envio = datetime.now()
        
        print(f"✅ Mensagem enviada para {enviados} de {total_empresas} empresas")
        return True
        
    except Exception as e:
        print(f"❌ Erro ao enviar mensagem agendada simples: {str(e)}")
        return False

def calcular_proximo_envio(data_atual, recorrencia):
    if recorrencia == 'mensal':
        # Adicionar 1 mês
        if data_atual.month == 12:
            return data_atual.replace(year=data_atual.year + 1, month=1)
        else:
            return data_atual.replace(month=data_atual.month + 1)
    elif recorrencia == 'trimestral':
        return data_atual + timedelta(days=90)
    elif recorrencia == 'semestral':
        return data_atual + timedelta(days=180)
    elif recorrencia == 'anual':
        return data_atual.replace(year=data_atual.year + 1)
    else:  # unico
        return data_atual

@app.route('/agendar_envio_documentos', methods=['POST'])
def agendar_envio_documentos():
    try:
        data = request.get_json()
        print("📦 Dados recebidos no agendamento:", data)
        
        # Validar dados obrigatórios
        required_fields = ['titulo', 'mensagem', 'assunto', 'arquivos_ids', 'empresas_ids', 'data_envio']
        for field in required_fields:
            if field not in data:
                print(f"❌ Campo faltando: {field}")
                return jsonify({'success': False, 'error': f'Campo {field} é obrigatório'}), 400

        # Converter a string de data para objeto datetime
        data_envio = datetime.strptime(data['data_envio'], '%Y-%m-%dT%H:%M')
        
        # Verificar se as empresas existem
        empresas_ids = data['empresas_ids']
        if not isinstance(empresas_ids, list):
            empresas_ids = [empresas_ids]
        
        # Verificar se os arquivos existem
        arquivos_ids = data['arquivos_ids']
        arquivos = Arquivo.query.filter(Arquivo.id.in_(arquivos_ids)).all()
        if len(arquivos) != len(arquivos_ids):
            print(f"❌ Arquivos não encontrados. Esperados: {arquivos_ids}, Encontrados: {[a.id for a in arquivos]}")
            return jsonify({'success': False, 'error': 'Alguns arquivos não foram encontrados'}), 404

        # Criar uma nova mensagem agendada para documentos
        mensagem_agendada = MensagemAgendada(
            titulo=data['titulo'],
            mensagem=data['mensagem'],
            tipo_empresa='selecionadas',
            enviar_email=data.get('enviar_email', False),
            enviar_whatsapp=data.get('enviar_whatsapp', False),
            data_proximo_envio=data_envio,
            recorrencia='unico',
            ativo=True,
            tipo_envio='documentos',
            empresas_ids=','.join(map(str, empresas_ids)),
            arquivos_ids=','.join(map(str, arquivos_ids)),
            assunto=data.get('assunto', '')
        )
        
        db.session.add(mensagem_agendada)
        db.session.commit()

        print(f"✅ Agendamento criado com sucesso: ID {mensagem_agendada.id}")
        print(f"   Data: {data_envio}")
        print(f"   Empresas: {empresas_ids}")
        print(f"   Arquivos: {arquivos_ids}")

        return jsonify({
            'success': True, 
            'message': 'Agendamento criado com sucesso', 
            'id': mensagem_agendada.id,
            'arquivos_agendados': arquivos_ids
        })
    
    except Exception as e:
        db.session.rollback()
        print(f"❌ Erro ao criar agendamento: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500
           
@app.route('/empresa_mei/excluir/<int:id>')
def excluir_empresa_mei(id):
    empresa = EmpresaMEI.query.get_or_404(id)
    
    try:
        # Primeiro exclui todos os arquivos associados
        ArquivoMEI.query.filter_by(empresa_mei_id=id).delete()
        
        # Depois exclui a empresa
        db.session.delete(empresa)
        db.session.commit()
        
        flash('Empresa MEI e seus arquivos associados foram excluídos com sucesso!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erro ao excluir empresa MEI: {str(e)}', 'danger')
    
    return redirect(url_for('lista_empresas_mei'))

@app.route('/verificar_documentos_mei')
def verificar_documentos_mei():
    competencia = request.args.get('competencia')
    
    if not competencia:
        flash('Por favor, informe uma competência no formato MM/AAAA', 'danger')
        return redirect(url_for('dashboard'))
    
    empresas = EmpresaMEI.query.all()
    
    # Lista de categorias específicas para MEI
    categorias = ['PGDAS', 'Parcelamento Convencional', 'Parcelamento União']
    
    # Preparar dados para a tabela
    dados_empresas = []
    for empresa in empresas:
        empresa_data = {
            'id': empresa.id,
            'razao_social': empresa.razao_social,
            'documentos': {}
        }
        
        for categoria in categorias:
            # Verificar se existe documento para esta empresa, competência e categoria
            documento = ArquivoMEI.query.filter_by(
                empresa_mei_id=empresa.id,
                competencia=competencia,
                categoria=categoria
            ).first()
            
            empresa_data['documentos'][categoria] = '✅' if documento else '❌'
        
        dados_empresas.append(empresa_data)
    
    return render_template(
        'verificar_documentos_mei.html',
        competencia=competencia,
        empresas=dados_empresas,
        categorias=categorias
    )

@app.route('/alterar_status_documento_mei', methods=['POST'])
def alterar_status_documento_mei():
    try:
        data = request.get_json()
        empresa_id = data['empresa_id']
        competencia = data['competencia']
        categoria = data['categoria']
        status = data['status']  # 'presente' ou 'ausente'
        
        # Verifica se já existe um documento para esta combinação
        documento = ArquivoMEI.query.filter_by(
            empresa_mei_id=empresa_id,
            competencia=competencia,
            categoria=categoria
        ).first()
        
        if status == 'presente' and not documento:
            # Cria um registro fictício (sem arquivo real)
            novo_arquivo = ArquivoMEI(
                nome=f"Verificação_{categoria}_{competencia}",
                caminho="",  # Caminho vazio para documentos fictícios
                competencia=competencia,
                vencimento="01/" + competencia,  # Data fictícia
                categoria=categoria,
                empresa_mei_id=empresa_id,
                enviado=False
            )
            db.session.add(novo_arquivo)
            db.session.commit()
            return jsonify({'success': True, 'novo_icone': '✅'})
        
        elif status == 'ausente' and documento:
            # Remove o documento
            db.session.delete(documento)
            db.session.commit()
            return jsonify({'success': True, 'novo_icone': '❌'})
        
        # Se o status já está correto, apenas retorna sucesso
        return jsonify({
            'success': True,
            'novo_icone': '✅' if documento else '❌'
        })
    
    except Exception as e:
        print("Erro na rota alterar_status_documento_mei:", str(e))
        return jsonify({'success': False, 'error': str(e)}), 500
    
@app.route('/importar_empresas_mei', methods=['GET', 'POST'])
def importar_empresas_mei():
    if request.method == 'POST':
        if 'arquivo' not in request.files:
            flash('Nenhum arquivo selecionado!', 'danger')
            return redirect(url_for('importar_empresas_mei'))
        
        arquivo = request.files['arquivo']
        if arquivo.filename == '':
            flash('Nenhum arquivo selecionado!', 'danger')
            return redirect(url_for('importar_empresas_mei'))
        
        if arquivo and arquivo.filename.endswith(('.xlsx', '.xls')):
            try:
                df = pd.read_excel(arquivo)
                
                # Verificar colunas obrigatórias
                colunas_obrigatorias = ['cnpj', 'razao_social', 'cpf', 'codigo_acesso', 'numero_parcelamento_sispar', 'email', 'whatsapp']
                for coluna in colunas_obrigatorias:
                    if coluna not in df.columns:
                        flash(f'Coluna "{coluna}" não encontrada no arquivo!', 'danger')
                        return redirect(url_for('importar_empresas_mei'))
                
                empresas_adicionadas = 0
                empresas_erro = 0
                
                for _, row in df.iterrows():
                    # Formatar CNPJ
                    cnpj = str(row['cnpj']).replace('.', '').replace('/', '').replace('-', '')
                    cnpj_formatado = f'{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}'
                    
                    # Formatar CPF
                    cpf = str(row['cpf']).replace('.', '').replace('-', '')
                    cpf_formatado = f'{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}'
                    
                    try:
                        empresa_mei = EmpresaMEI(
                            cnpj=cnpj_formatado,
                            razao_social=row['razao_social'],
                            cpf=cpf_formatado,
                            codigo_acesso=str(row['codigo_acesso']),
                            numero_parcelamento_sispar=str(row['numero_parcelamento_sispar']),
                            email=row['email'],
                            whatsapp=row['whatsapp']
                        )
                        db.session.add(empresa_mei)
                        db.session.commit()
                        empresas_adicionadas += 1
                    except IntegrityError:
                        db.session.rollback()
                        empresas_erro += 1
                    except Exception as e:
                        db.session.rollback()
                        empresas_erro += 1
                        print(f"Erro ao importar empresa MEI: {str(e)}")
                
                flash(f'Importação concluída! {empresas_adicionadas} empresas MEI adicionadas, {empresas_erro} com erro.', 'success')
                return redirect(url_for('lista_empresas_mei'))
                
            except Exception as e:
                flash(f'Erro ao processar arquivo: {str(e)}', 'danger')
                return redirect(url_for('importar_empresas_mei'))
        else:
            flash('Formato de arquivo inválido! Use .xlsx ou .xls', 'danger')
            return redirect(url_for('importar_empresas_mei'))
    
    return render_template('importar_empresas_mei.html')

@app.route('/empresa_mei/editar/<int:id>', methods=['GET', 'POST'])
def editar_empresa_mei(id):
    empresa = EmpresaMEI.query.get_or_404(id)
    
    if request.method == 'POST':
        empresa.cnpj = request.form['cnpj']
        empresa.razao_social = request.form['razao_social']
        empresa.cpf = request.form['cpf']
        empresa.codigo_acesso = request.form['codigo_acesso']
        empresa.numero_parcelamento_sispar = request.form['numero_parcelamento_sispar']
        empresa.email = request.form['email']
        empresa.whatsapp = request.form['whatsapp']
        
        try:
            db.session.commit()
            flash('Empresa MEI atualizada com sucesso!', 'success')
            return redirect(url_for('lista_empresas_mei'))
        except IntegrityError:
            db.session.rollback()
            flash('Já existe uma empresa MEI com este CNPJ!', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Erro ao atualizar empresa MEI: {str(e)}', 'danger')
    
    return render_template('editar_empresa_mei.html', empresa=empresa)

@app.route('/todos_documentos')
def todos_documentos():
    # Mostrar todos os documentos ordenados pelos mais recentes primeiro
    arquivos = Arquivo.query.order_by(Arquivo.id.desc()).all()
    return render_template('todos_documentos.html', arquivos=arquivos)

@app.route('/whatsapp_qr')
def whatsapp_qr():
    return render_template('whatsapp_qr.html')

@app.route('/envio_automatico')
def envio_automatico():
    documentos_processados = session.get('documentos_processados', {})
    
    if not documentos_processados:
        flash('Nenhum documento processado encontrado!', 'danger')
        return redirect(url_for('processar_documentos'))
    
    return render_template('envio_automatico.html', documentos=documentos_processados)

def processar_documentos_diretorio(caminho, competencia, categorias_filtro=None, empresas_selecionadas=None):
    # Mapeamento de palavras-chave para categorias
    mapeamento_categorias = {
        'fgts mensal': 'FGTS',
        'Extrato Mensal': 'Folha de Pagamento',
        'Parcelamento': 'Parcelamento',
        'simples nacional': 'Simples Nacional',
        'das': 'Simples Nacional',
        'cp seguros': 'INSS',
        'cp segurados': 'INSS',
        'nota fiscal': 'Notas Fiscais',
        'um banco   ': 'Honorários',
        'cora.com.br': 'Honorários',  # Adicionado para garantir
    }
    
    documentos_encontrados = defaultdict(list)
    
    # DEBUG: Mostrar filtros recebidos
    print(f"🔍 DEBUG - Filtro categoria recebido: {categorias_filtro}")
    print(f"🔍 DEBUG - Tipo do filtro: {type(categorias_filtro)}")
    
    # CORREÇÃO: Garantir que categorias_filtro seja uma lista
    if categorias_filtro is None:
        categorias_filtro = []
    
    # Se for string única, converter para lista
    if isinstance(categorias_filtro, str):
        if categorias_filtro == 'Todos':
            categorias_filtro = []
        else:
            categorias_filtro = [categorias_filtro]
    
    print(f"🔍 DEBUG - Categorias filtro processadas: {categorias_filtro}")
    print(f"🔍 DEBUG - Número de categorias no filtro: {len(categorias_filtro)}")
    
    # Converter empresas_selecionadas para lista de IDs inteiros
    empresas_ids = []
    if empresas_selecionadas:
        try:
            empresas_ids = [int(emp_id) for emp_id in empresas_selecionadas]
        except (ValueError, TypeError):
            print("❌ Erro ao converter IDs de empresas selecionadas")
            empresas_ids = []
    
    print(f"🔍 DEBUG - Empresas selecionadas: {empresas_ids}")
    
    # Contadores para debug
    total_arquivos = 0
    arquivos_processados = 0
    arquivos_filtrados_categoria = 0
    arquivos_filtrados_empresa = 0
    arquivos_sem_categoria = 0
    arquivos_sem_empresa = 0
    
    # Buscar todos os arquivos PDF no diretório e subdiretórios
    for root, dirs, files in os.walk(caminho):
        for arquivo in files:
            if arquivo.lower().endswith('.pdf'):
                total_arquivos += 1
                caminho_arquivo = os.path.join(root, arquivo)
                
                try:
                    # Extrair texto do PDF
                    texto = extrair_texto_pdf(caminho_arquivo)
                    if not texto:
                        continue
                    
                    # Identificar categoria com regras de prioridade
                    categoria = identificar_categoria(texto, mapeamento_categorias)
                    if not categoria:
                        arquivos_sem_categoria += 1
                        continue
                    
                    # DEBUG: Mostrar categoria identificada
                    print(f"📄 Arquivo: {arquivo} → Categoria: {categoria}")
                    
                    # Aplicar filtro de categoria - LÓGICA CORRIGIDA
                    # Se há categorias no filtro E a categoria do arquivo NÃO está na lista → filtrar
                    if categorias_filtro and categoria not in categorias_filtro:
                        arquivos_filtrados_categoria += 1
                        print(f"   ⏩ Filtrado por categoria: {categoria} não está em {categorias_filtro}")
                        continue
                    
                    # Identificar empresa
                    empresa_info = identificar_empresa(texto)
                    if not empresa_info:
                        arquivos_sem_empresa += 1
                        continue
                    
                    # Aplicar filtro de empresas selecionadas
                    if empresas_ids and empresa_info['id'] not in empresas_ids:
                        arquivos_filtrados_empresa += 1
                        print(f"   ⏩ Filtrado por empresa: {empresa_info['id']} não está em {empresas_ids}")
                        continue
                    
                    # Adicionar à lista de documentos processados
                    documentos_encontrados[empresa_info['id']].append({
                        'caminho': caminho_arquivo,
                        'nome_arquivo': arquivo,
                        'categoria': categoria,
                        'competencia': competencia,
                        'empresa_nome': empresa_info['nome'],
                        'vencimento': determinar_vencimento(competencia, categoria),
                        'pasta_origem': os.path.basename(root)
                    })
                    
                    arquivos_processados += 1
                    print(f"   ✅ Aceito: {categoria} para {empresa_info['nome']}")
                    
                except Exception as e:
                    print(f"❌ Erro ao processar arquivo {arquivo}: {str(e)}")
                    continue
    
    # Relatório final de debug
    print(f"\n📊 RELATÓRIO DE PROCESSAMENTO:")
    print(f"   Total de arquivos PDF encontrados: {total_arquivos}")
    print(f"   Arquivos processados com sucesso: {arquivos_processados}")
    print(f"   Arquivos filtrados por categoria: {arquivos_filtrados_categoria}")
    print(f"   Arquivos filtrados por empresa: {arquivos_filtrados_empresa}")
    print(f"   Arquivos sem categoria identificada: {arquivos_sem_categoria}")
    print(f"   Arquivos sem empresa identificada: {arquivos_sem_empresa}")
    print(f"   Empresas com documentos: {len(documentos_encontrados)}")
    
    # Log detalhado das empresas encontradas
    for empresa_id, documentos in documentos_encontrados.items():
        empresa_nome = documentos[0]['empresa_nome'] if documentos else "N/A"
        categorias_encontradas = set(doc['categoria'] for doc in documentos)
        print(f"   📋 {empresa_nome}: {len(documentos)} documentos - Categorias: {', '.join(categorias_encontradas)}")
    
    # Remover empresas sem documentos (listas vazias)
    documentos_encontrados = {k: v for k, v in documentos_encontrados.items() if v}
    
    return documentos_encontrados

def extrair_texto_pdf(caminho_arquivo):
    texto = ""
    try:
        with open(caminho_arquivo, 'rb') as arquivo:
            leitor = PyPDF2.PdfReader(arquivo)
            for pagina in leitor.pages:
                texto += pagina.extract_text() + " "
        return texto.lower()
    except Exception as e:
        print(f"Erro ao ler PDF {caminho_arquivo}: {str(e)}")
        return ""

def identificar_categoria(texto, mapeamento_categorias):
    """
    Identifica a categoria com base no texto do PDF, com regras de prioridade:
    1. Se contém 'cora.com.br' -> 'Honorários' (prioridade máxima)
    2. Se contém 'folha mensal' E 'extrato mensal' -> 'Folha de Pagamento'
    3. Se contém 'folha mensal' -> 'Contracheque'
    4. Demais mapeamentos normais
    """
    texto_lower = texto.lower()
    
    # Prioridade 1: cora.com.br -> Honorários (exclusivo)
    if 'cora.com.br' in texto_lower:
        return 'Honorários'
        # Prioridade 1: cora.com.br -> Honorários (exclusivo)
    
    if 'nota fiscal' in texto_lower:
        return 'Notas Fiscais'
    
    # Prioridade 2: folha mensal + extrato mensal -> Folha de Pagamento
    if 'folha mensal' in texto_lower and 'extrato mensal' in texto_lower:
        return 'Folha de Pagamento'
    
    # Prioridade 3: folha mensal -> Contracheque
    if 'folha mensal' in texto_lower:
        return 'Contracheque'
    
    # Demais mapeamentos (verificação normal)
    for palavra_chave, categoria in mapeamento_categorias.items():
        if palavra_chave in texto_lower:
            return categoria
    
    return None

def identificar_empresa(texto):
    # Primeiro, tentar encontrar CNPJ ou CPF no texto
    padrao_cnpj_cpf = re.compile(r'(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})|(\d{3}\.\d{3}\.\d{3}-\d{2})|(\d{14})|(\d{11})|(\d{2}\.\d{3}\.\d{3})|(\d{3}\.\d{3}\.\d{3})|(\d{8})|(\d{9})')
    correspondencias = padrao_cnpj_cpf.findall(texto)
    
    cpf_cnpjs_encontrados = []
    for cnpj_completo, cpf_completo, cnpj_simples, cpf_simples, cnpj_parcial1, cpf_parcial1, cnpj_parcial2, cpf_parcial2 in correspondencias:
        if cnpj_completo:
            cnpj_limpo = cnpj_completo.replace('.', '').replace('/', '').replace('-', '')
            cpf_cnpjs_encontrados.append(('CNPJ', cnpj_limpo[:8]))  # Pegar apenas os primeiros 8 dígitos
        elif cpf_completo:
            cpf_limpo = cpf_completo.replace('.', '').replace('-', '')
            cpf_cnpjs_encontrados.append(('CPF', cpf_limpo))
        elif cnpj_simples:
            cpf_cnpjs_encontrados.append(('CNPJ', cnpj_simples[:8]))  # Pegar apenas os primeiros 8 dígitos
        elif cpf_simples:
            cpf_cnpjs_encontrados.append(('CPF', cpf_simples))
        elif cnpj_parcial1:  # Formato 36.662.174
            cnpj_limpo = cnpj_parcial1.replace('.', '')
            cpf_cnpjs_encontrados.append(('CNPJ', cnpj_limpo))
        elif cpf_parcial1:  # Formato 366.621.740
            cpf_limpo = cpf_parcial1.replace('.', '')
            cpf_cnpjs_encontrados.append(('CPF', cpf_limpo))
        elif cnpj_parcial2:  # Formato 36662174 (8 dígitos)
            cpf_cnpjs_encontrados.append(('CNPJ', cnpj_parcial2))
        elif cpf_parcial2:  # Formato 366621740 (9 dígitos)
            cpf_cnpjs_encontrados.append(('CPF', cpf_parcial2))
    
    # Remover duplicatas
    cpf_cnpjs_encontrados = list(set(cpf_cnpjs_encontrados))
    
    # Buscar empresas no banco de dados pelos primeiros dígitos do CNPJ/CPF
    for tipo, parcial in cpf_cnpjs_encontrados:
        empresas = Empresa.query.filter(
            Empresa.tipo == tipo,
            Empresa.cpf_cnpj.like(f"%{parcial}%")
        ).all()
        if empresas:
            return {'id': empresas[0].id, 'nome': empresas[0].razao_social}
    
    # Se não encontrou por CPF/CNPJ, tentar por nome da empresa
    empresas = Empresa.query.all()
    for empresa in empresas:
        # Procurar pelo nome da empresa no texto
        nome_sem_acentos = remover_acentos(empresa.razao_social.lower())
        texto_sem_acentos = remover_acentos(texto)
        
        # Verificar se o nome da empresa aparece no texto
        if nome_sem_acentos in texto_sem_acentos:
            return {'id': empresa.id, 'nome': empresa.razao_social}
    
    return None

def remover_acentos(texto):
    import unicodedata
    texto_normalizado = unicodedata.normalize('NFD', texto)
    return ''.join(c for c in texto_normalizado if unicodedata.category(c) != 'Mn')

def determinar_vencimento(competencia, categoria):
    # Parse da competência (MM/YYYY)
    mes = int(competencia[:2])
    ano = int(competencia[3:])
    
    # Lógica específica para cada categoria
    if categoria == 'Contracheque':
        return calcular_quinto_dia_util_mes_subsequente(mes, ano)
    elif categoria in ['FGTS', 'INSS']:
        # FGTS e INSS: dia 20, antecipa se cair em fim de semana/feriado
        return calcular_vencimento_com_regra(mes, ano, 20, 'antecipado')
    elif categoria == 'Simples Nacional':
        # Simples Nacional: dia 20, posterga se cair em fim de semana/feriado
        return calcular_vencimento_com_regra(mes, ano, 20, 'postergado')
    elif categoria == 'Parcelamento':
        return calcular_ultimo_dia_util_mes_subsequente(mes, ano)
    
def is_dia_util(date):
    """Verifica se a data é um dia útil (segunda a sexta, exceto feriados)"""
    # Verificar se é final de semana
    if date.weekday() >= 5:  # 5 = sábado, 6 = domingo
        return False
    
    # Verificar se é feriado (usando a biblioteca holidays para Brasil)
    try:
        br_holidays = holidays.Brazil()
        return date not in br_holidays
    except:
        # Fallback básico se holidays não estiver disponível
        feriados_fixos = [
            (1, 1),   # Ano Novo
            (4, 21),  # Tiradentes
            (5, 1),   # Dia do Trabalho
            (9, 7),   # Independência
            (10, 12), # Nossa Senhora Aparecida
            (11, 2),  # Finados
            (11, 15), # Proclamação da República
            (12, 25)  # Natal
        ]
        return (date.month, date.day) not in feriados_fixos

def calcular_vencimento_com_regra(mes, ano, dia_vencimento, regra):
    """Calcula vencimento com regra de antecipação/postergação"""
    # Calcular mês subsequente
    if mes == 12:
        mes_subsequente = 1
        ano_subsequente = ano + 1
    else:
        mes_subsequente = mes + 1
        ano_subsequente = ano
    
    data = datetime(ano_subsequente, mes_subsequente, dia_vencimento)
    
    if not is_dia_util(data):
        if regra == 'antecipado':
            # Move backward até encontrar dia útil (antecipa)
            while not is_dia_util(data):
                data -= timedelta(days=1)
        elif regra == 'postergado':
            # Move forward até encontrar dia útil (posterga)
            while not is_dia_util(data):
                data += timedelta(days=1)
    
    return data.strftime('%d/%m/%Y')


# Função para criar as colunas manualmente - ADICIONE ESTA FUNÇÃO
# Função para criar as colunas manualmente - VERSÃO CORRIGIDA
def criar_colunas_recorrencia():
    """Cria as colunas de recorrência manualmente se não existirem"""
    with app.app_context():
        try:
            print("🔍 Verificando e criando colunas de recorrência...")
            
            # Usar uma conexão SQLite direta para evitar problemas com SQLAlchemy
            import sqlite3
            conn = sqlite3.connect('c:/deep/database.db')
            cursor = conn.cursor()
            
            # Primeiro, verificar quais colunas já existem
            cursor.execute("PRAGMA table_info(tarefa)")
            colunas_existentes = [col[1] for col in cursor.fetchall()]
            print(f"Colunas existentes: {colunas_existentes}")
            
            # Lista de colunas para criar
            colunas_para_criar = [
                ('recorrencia', 'VARCHAR(20) DEFAULT "nenhuma"'),
                ('dia_semana', 'VARCHAR(10)'),
                ('data_recorrencia', 'DATETIME'),
                ('tarefa_original_id', 'INTEGER'),
                ('proxima_recorrencia', 'DATETIME')
            ]
            
            for coluna, tipo in colunas_para_criar:
                if coluna in colunas_existentes:
                    print(f"✅ Coluna {coluna} já existe")
                else:
                    print(f"🔄 Criando coluna {coluna}...")
                    try:
                        cursor.execute(f"ALTER TABLE tarefa ADD COLUMN {coluna} {tipo}")
                        print(f"✅ Coluna {coluna} criada com sucesso")
                    except Exception as e:
                        print(f"❌ Erro ao criar coluna {coluna}: {e}")
            
            # Commit das mudanças
            conn.commit()
            conn.close()
            
            print("🎉 Todas as colunas de recorrência foram verificadas/criadas!")
            
        except Exception as e:
            print(f"❌ Erro ao criar colunas: {e}")

def calcular_quinto_dia_util_mes_subsequente(mes, ano):
    """Calcula o 5º dia útil do mês subsequente"""
    # Calcular mês subsequente
    if mes == 12:
        mes_subsequente = 1
        ano_subsequente = ano + 1
    else:
        mes_subsequente = mes + 1
        ano_subsequente = ano
    
    dia = 1
    dias_uteis_encontrados = 0
    
    while dias_uteis_encontrados < 5:
        data = datetime(ano_subsequente, mes_subsequente, dia)
        if is_dia_util(data):
            dias_uteis_encontrados += 1
            if dias_uteis_encontrados == 5:
                return data.strftime('%d/%m/%Y')
        dia += 1
    
    # Fallback: retorna o último dia encontrado (nunca deveria chegar aqui)
    return data.strftime('%d/%m/%Y')

def calcular_vencimento_com_regra(mes, ano, dia_vencimento, regra):
    """Calcula vencimento com regra de antecipação/postergação"""
    # Calcular mês subsequente
    if mes == 12:
        mes_subsequente = 1
        ano_subsequente = ano + 1
    else:
        mes_subsequente = mes + 1
        ano_subsequente = ano
    
    data = datetime(ano_subsequente, mes_subsequente, dia_vencimento)
    
    if not is_dia_util(data):
        if regra == 'antecipado':
            # Move backward até encontrar dia útil
            while not is_dia_util(data):
                data -= timedelta(days=1)
        elif regra == 'postergado':
            # Move forward até encontrar dia útil
            while not is_dia_util(data):
                data += timedelta(days=1)
    
    return data.strftime('%d/%m/%Y')

def calcular_ultimo_dia_util_mes_subsequente(mes, ano):
    """Calcula o último dia útil do mês subsequente"""
    # Calcular mês subsequente
    if mes == 12:
        mes_subsequente = 1
        ano_subsequente = ano + 1
    else:
        mes_subsequente = mes + 1
        ano_subsequente = ano
    
    # Último dia do mês
    ultimo_dia = calendar.monthrange(ano_subsequente, mes_subsequente)[1]
    data = datetime(ano_subsequente, mes_subsequente, ultimo_dia)
    
    # Move backward até encontrar dia útil
    while not is_dia_util(data):
        data -= timedelta(days=1)
    
    return data.strftime('%d/%m/%Y')

@app.route('/processar_documentos', methods=['POST'])
def processar_documentos():
    caminho = request.form['caminho']
    competencia = request.form['competencia']
    filtro_categoria = request.form.getlist('filtro_categoria')  # MUDANÇA IMPORTANTE: usar getlist()
    empresas_selecionadas = request.form.getlist('empresas_selecionadas')

    print(f"🔍 DEBUG - Filtro categoria RAW: {filtro_categoria}")
    print(f"🔍 DEBUG - Tipo do filtro RAW: {type(filtro_categoria)}")

    # CORREÇÃO: Processar corretamente múltiplas categorias
    categorias_filtro = []
    
    if filtro_categoria:
        # Se "Todos" está selecionado sozinho ou com outras opções
        if 'Todos' in filtro_categoria:
            # Se só "Todos" foi selecionado, processa todas as categorias
            if len(filtro_categoria) == 1:
                categorias_filtro = []  # Lista vazia = sem filtro
            else:
                # Se "Todos" foi selecionado com outras categorias, remover "Todos"
                categorias_filtro = [cat for cat in filtro_categoria if cat != 'Todos']
        else:
            # Caso normal: usar as categorias selecionadas
            categorias_filtro = filtro_categoria
    
    print(f"🔍 DEBUG - Categorias filtro processadas: {categorias_filtro}")
    print(f"🔍 DEBUG - Número de categorias no filtro: {len(categorias_filtro)}")
    
    if not os.path.exists(caminho):
        flash('Diretório não encontrado!', 'danger')
        return redirect(url_for('verificar_documentos') + f'?competencia={competencia}')
 
    # Processar documentos - passar categorias_filtro como lista
    documentos_processados = processar_documentos_diretorio(
        caminho, competencia, categorias_filtro, empresas_selecionadas
    )

    if not documentos_processados:
        flash('Nenhum documento válido encontrado no diretório!', 'warning')
        return redirect(url_for('verificar_documentos') + f'?competencia={competencia}')
    
    # Armazenar documentos processados na sessão
    session['documentos_processados'] = documentos_processados
    session['competencia_processada'] = competencia
    
    # Armazenar o filtro aplicado para mostrar no template
    if categorias_filtro:
        session['filtro_categoria_aplicado'] = ', '.join(categorias_filtro)
    else:
        session['filtro_categoria_aplicado'] = 'Todos'

    # Criar mensagem de resumo
    total_docs = sum(len(docs) for docs in documentos_processados.values())
    mensagem_resumo = f'Processados {total_docs} documento(s) de {len(documentos_processados)} empresa(s).'
    
    if categorias_filtro:
        if len(categorias_filtro) > 1:
            mensagem_resumo += f' Filtro aplicado: {len(categorias_filtro)} categorias ({", ".join(categorias_filtro)})'
        else:
            mensagem_resumo += f' Filtro aplicado: {categorias_filtro[0]}'
    
    if empresas_selecionadas:
        mensagem_resumo += f' | Empresas selecionadas: {len(empresas_selecionadas)}'
    
    flash(mensagem_resumo, 'processamento')
    
    return redirect(url_for('verificar_documentos') + f'?competencia={competencia}')

@app.route('/enviar_documentos_processados', methods=['POST'])
def enviar_documentos_processados():
    documentos_processados = session.get('documentos_processados', {})
    competencia = session.get('competencia_processada', '')
    
    if not documentos_processados:
        flash('Nenhum documento processado encontrado!', 'danger')
        return redirect(url_for('verificar_documentos') + f'?competencia={competencia}')
    
    try:
        for empresa_id, documentos in documentos_processados.items():
            for doc in documentos:
                # Copiar arquivo para a pasta de uploads
                nome_arquivo = secure_filename(doc['nome_arquivo'])
                novo_caminho = os.path.join(app.config['UPLOAD_FOLDER'], nome_arquivo)
                
                # Copiar o arquivo
                import shutil
                shutil.copy2(doc['caminho'], novo_caminho)
                
                # Criar registro no banco de dados
                novo_arquivo = Arquivo(
                    nome=nome_arquivo,
                    caminho=novo_caminho,
                    competencia=doc['competencia'],
                    vencimento=doc['vencimento'] or "Não informado",
                    categoria=doc['categoria'],
                    empresa_id=empresa_id
                )
                db.session.add(novo_arquivo)
        
        db.session.commit()
        flash('Documentos processados e salvos com sucesso! Eles agora estão disponíveis para envio.', 'success')
        
        # Limpar sessão
        session.pop('documentos_processados', None)
        session.pop('competencia_processada', None)
        
        # Redirecionar para a página de envio
        return redirect(url_for('envio'))
        
    except Exception as e:
        db.session.rollback()
        flash(f'Erro ao processar documentos: {str(e)}', 'danger')
        return redirect(url_for('verificar_documentos') + f'?competencia={competencia}')

@app.route('/limpar_processamento')
def limpar_processamento():
    competencia = session.get('competencia_processada', '')
    session.pop('documentos_processados', None)
    session.pop('competencia_processada', None)
    session.pop('filtro_categoria_aplicado', None)  # Limpar também o filtro
    return redirect(url_for('verificar_documentos') + f'?competencia={competencia}')

@app.route('/empresas')
def lista_empresas():
    empresas = Empresa.query.all()
    return render_template('lista_empresas.html', empresas=empresas)

@app.route('/empresa/cadastrar', methods=['GET', 'POST'])
def cadastrar_empresa():
    if request.method == 'POST':
        cpf_cnpj = request.form['cpf_cnpj']
        tipo = request.form['tipo']
        
        # Limpar e validar CPF/CNPJ
        cpf_cnpj_limpo = cpf_cnpj.replace('.', '').replace('/', '').replace('-', '')
        
        if tipo == 'CPF' and len(cpf_cnpj_limpo) != 11:
            flash('CPF deve ter 11 dígitos!', 'danger')
            return render_template('cadastro_empresa.html')
        
        if tipo == 'CNPJ' and len(cpf_cnpj_limpo) != 14:
            flash('CNPJ deve ter 14 dígitos!', 'danger')
            return render_template('cadastro_empresa.html')
        
        razao_social = None
        email_auto = None
        telefone_auto = None
        
        # Consulta na BrasilAPI apenas para CNPJ
        if tipo == 'CNPJ':
            try:
                response = requests.get(f'https://brasilapi.com.br/api/cnpj/v1/{cpf_cnpj_limpo}')
                data = response.json()
                
                if 'razao_social' in data:
                    razao_social = data.get('razao_social')
                    email_auto = data.get('email')
                    
                    # Captura o telefone, priorizando o primeiro campo
                    telefone_auto = data.get('ddd_telefone_1') or data.get('ddd_telefone_2')
                    
                    # Formata telefone (ex: 1131411000 -> (11) 3141-1000)
                    if telefone_auto and len(telefone_auto) >= 10:
                        ddd = telefone_auto[:2]
                        num = telefone_auto[2:]
                        if len(num) == 8:
                            telefone_auto = f"({ddd}) {num[:4]}-{num[4:]}"
                        elif len(num) == 9:
                            telefone_auto = f"({ddd}) {num[:5]}-{num[5:]}"
                else:
                    flash('CNPJ não encontrado!', 'danger')
                    return render_template('cadastro_empresa.html')
            except Exception as e:
                print(f"Erro ao consultar CNPJ: {e}")
                flash('Erro ao consultar CNPJ. Tente novamente.', 'danger')
                return render_template('cadastro_empresa.html')
        else:
            razao_social = request.form['razao_social']
            email_auto = request.form['email']
            telefone_auto = request.form['whatsapp']
        
        # Formatar CPF/CNPJ
        if tipo == 'CPF':
            cpf_cnpj_formatado = f'{cpf_cnpj_limpo[:3]}.{cpf_cnpj_limpo[3:6]}.{cpf_cnpj_limpo[6:9]}-{cpf_cnpj_limpo[9:]}'
        else:
            cpf_cnpj_formatado = f'{cpf_cnpj_limpo[:2]}.{cpf_cnpj_limpo[2:5]}.{cpf_cnpj_limpo[5:8]}/{cpf_cnpj_limpo[8:12]}-{cpf_cnpj_limpo[12:]}'
        
        empresa = Empresa(
            cpf_cnpj=cpf_cnpj_formatado,
            tipo=tipo,
            razao_social=razao_social,
            email=email_auto or request.form['email'],
            whatsapp=telefone_auto or request.form['whatsapp']
        )
        
        try:
            db.session.add(empresa)
            db.session.commit()
            flash('Empresa cadastrada com sucesso!', 'success')
            return redirect(url_for('lista_empresas'))
        except IntegrityError:
            db.session.rollback()
            flash('Já existe uma empresa com este CPF/CNPJ!', 'danger')
    
    return render_template('cadastro_empresa.html')


@app.route('/empresa/editar/<int:id>', methods=['GET', 'POST'])
def editar_empresa(id):
    empresa = Empresa.query.get_or_404(id)
    
    if request.method == 'POST':
        empresa.cpf_cnpj = request.form['cpf_cnpj']
        empresa.tipo = request.form['tipo']
        empresa.razao_social = request.form['razao_social']
        empresa.email = request.form['email']
        empresa.whatsapp = request.form['whatsapp']
        
        try:
            db.session.commit()
            flash('Empresa atualizada com sucesso!', 'success')
            return redirect(url_for('lista_empresas'))
        except IntegrityError:
            db.session.rollback()
            flash('Já existe uma empresa com este CPF/CNPJ!', 'danger')
        except Exception as e:
            db.session.rollback()
            flash(f'Erro ao atualizar empresa: {str(e)}', 'danger')
    
    return render_template('editar_empresa.html', empresa=empresa)
@app.route('/importar_empresas', methods=['GET', 'POST'])
def importar_empresas():
    if request.method == 'POST':
        if 'arquivo' not in request.files:
            flash('Nenhum arquivo selecionado!', 'danger')
            return redirect(url_for('importar_empresas'))
        
        arquivo = request.files['arquivo']
        if arquivo.filename == '':
            flash('Nenhum arquivo selecionado!', 'danger')
            return redirect(url_for('importar_empresas'))
        
        if arquivo and arquivo.filename.endswith(('.xlsx', '.xls')):
            try:
                df = pd.read_excel(arquivo)
                
                # Verificar colunas obrigatórias
                colunas_obrigatorias = ['cpf_cnpj', 'razao_social', 'email', 'whatsapp']
                for coluna in colunas_obrigatorias:
                    if coluna not in df.columns:
                        flash(f'Coluna "{coluna}" não encontrada no arquivo!', 'danger')
                        return redirect(url_for('importar_empresas'))
                
                empresas_adicionadas = 0
                empresas_erro = 0
                
                for _, row in df.iterrows():
                    # Determinar tipo (CPF ou CNPJ)
                    cpf_cnpj = str(row['cpf_cnpj']).replace('.', '').replace('/', '').replace('-', '')
                    tipo = 'CPF' if len(cpf_cnpj) == 11 else 'CNPJ'
                    
                    # Formatar CPF/CNPJ
                    if tipo == 'CPF':
                        cpf_cnpj_formatado = f'{cpf_cnpj[:3]}.{cpf_cnpj[3:6]}.{cpf_cnpj[6:9]}-{cpf_cnpj[9:]}'
                    else:
                        cpf_cnpj_formatado = f'{cpf_cnpj[:2]}.{cpf_cnpj[2:5]}.{cpf_cnpj[5:8]}/{cpf_cnpj[8:12]}-{cpf_cnpj[12:]}'
                    
                    try:
                        empresa = Empresa(
                            cpf_cnpj=cpf_cnpj_formatado,
                            tipo=tipo,
                            razao_social=row['razao_social'],
                            email=row['email'],
                            whatsapp=row['whatsapp']
                        )
                        db.session.add(empresa)
                        db.session.commit()
                        empresas_adicionadas += 1
                    except IntegrityError:
                        db.session.rollback()
                        empresas_erro += 1
                    except Exception as e:
                        db.session.rollback()
                        empresas_erro += 1
                        print(f"Erro ao importar empresa: {str(e)}")
                
                flash(f'Importação concluída! {empresas_adicionadas} empresas adicionadas, {empresas_erro} com erro.', 'success')
                return redirect(url_for('lista_empresas'))
                
            except Exception as e:
                flash(f'Erro ao processar arquivo: {str(e)}', 'danger')
                return redirect(url_for('importar_empresas'))
        else:
            flash('Formato de arquivo inválido! Use .xlsx ou .xls', 'danger')
            return redirect(url_for('importar_empresas'))
    
    return render_template('importar_empresas.html')

@app.route('/empresa/excluir/<int:id>')
def excluir_empresa(id):
    empresa = Empresa.query.get_or_404(id)
    
    try:
        # Primeiro exclui todos os arquivos associados
        Arquivo.query.filter_by(empresa_id=id).delete()
        
        # Depois exclui a empresa
        db.session.delete(empresa)
        db.session.commit()
        
        flash('Empresa e seus arquivos associados foram excluídos com sucesso!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Erro ao excluir empresa: {str(e)}', 'danger')
    
    return redirect(url_for('lista_empresas'))

@app.route('/envio_massa', methods=['GET', 'POST'])
def envio_massa():
    if request.method == 'POST':
        tipo_empresa = request.form['tipo_empresa']
        empresas_ids = request.form.getlist('empresas')
        mensagem = request.form['mensagem']
        assunto_personalizado = request.form['assunto']
        enviar_email = 'enviar_email' in request.form
        enviar_whatsapp = 'enviar_whatsapp' in request.form
        
        # Determinar qual modelo de empresa usar
        if tipo_empresa == 'normal':
            empresas = Empresa.query.filter(Empresa.id.in_(empresas_ids)).all()
        else:
            empresas = EmpresaMEI.query.filter(EmpresaMEI.id.in_(empresas_ids)).all()
        
        if not empresas:
            flash('Nenhuma empresa selecionada!', 'danger')
            return redirect(url_for('envio_massa'))
        
        success = True
        
        for empresa in empresas:
            if enviar_email:
                if not enviar_mensagem_email(
                    destinatario=empresa.email,
                    mensagem=mensagem,
                    assunto=assunto_personalizado,
                    empresa=empresa.razao_social
                ):
                    success = False
                    flash(f'Erro ao enviar e-mail para {empresa.razao_social}!', 'danger')
            
            if enviar_whatsapp:
                whatsapp_result = enviar_mensagem_whatsapp_massa(
                    numero=empresa.whatsapp,
                    mensagem=mensagem,
                    empresa=empresa.razao_social
                )
                
                if not whatsapp_result:
                    success = False
                    flash(f'Erro ao enviar WhatsApp para {empresa.whatsapp}!', 'danger')
        
        if success:
            flash('Mensagens enviadas com sucesso para as empresas selecionadas!', 'success')
        
        return redirect(url_for('dashboard'))
    
    # GET - Mostrar formulário
    tipo_empresa = request.args.get('tipo_empresa', 'normal')
    
    if tipo_empresa == 'normal':
        empresas = Empresa.query.order_by(Empresa.razao_social).all()
    else:
        empresas = EmpresaMEI.query.order_by(EmpresaMEI.razao_social).all()
        
    return render_template('envio_massa.html', empresas=empresas, tipo_empresa=tipo_empresa)

# Adicionar esta nova função para envio em massa pelo WhatsApp
def enviar_mensagem_whatsapp_massa(numero, mensagem, empresa):
    try:
        # Formatar número (remover tudo que não é dígito e garantir código do país)
        numero_limpo = ''.join(filter(str.isdigit, numero))
        if not numero_limpo.startswith('55'):
            numero_limpo = '55' + numero_limpo

        # Montar mensagem completa
        mensagem_completa = f"""*Olá, {empresa}* 👋

{mensagem}

Atenciosamente,
Lucas Araújo dos Santos
Contador | CRC-BA 046968/O
(75) 98120-0125"""

        # Payload para API Node.js (sem arquivos para envio em massa)
        payload = {
            'number': numero_limpo,
            'message': mensagem_completa,
            'files': []  # Sem arquivos no envio em massa
        }

        # Enviar para servidor WhatsApp
        response = requests.post(
            'f{WHATSAPP_SERVER_URL}/send-message',
            json=payload,
            timeout=30
        )

        if response.status_code == 200:
            print(f"WhatsApp enviado com sucesso para {numero}")
            return True
        else:
            print(f"Erro no servidor WhatsApp para {numero}: {response.text}")
            return False

    except requests.exceptions.RequestException as e:
        print(f"Erro de conexão com servidor WhatsApp para {numero}: {e}")
        return False
    except Exception as e:
        print(f"Erro inesperado para {numero}: {e}")
        return False

def enviar_mensagem_email(destinatario, mensagem, assunto, empresa):
    try:
        # Validação básica do email
        if not destinatario or '@' not in destinatario:
            print(f"E-mail inválido: {destinatario}")
            return False
        
        msg = MIMEMultipart()  # CORRIGIDO: era 'message', deve ser 'msg'
        msg['From'] = app.config['EMAIL_USER']
        msg['To'] = destinatario
        msg['Subject'] = f"{assunto}"

        mensagem_html = mensagem.replace('\n', '<br>')
        
        corpo = f"""
        <html>
            <body style="font-family: Arial, sans-serif; color: #2c3e50; line-height: 1.6;">
                <div style="background-color: #f8f9fa; padding: 15px; border-radius: 5px;">
                <strong>Prezados (a),</strong><br>
                    {mensagem_html}
                </div>
                <p>Atenciosamente,</p>
                <div style="margin-top: 20px; padding-top: 10px; border-top: 1px solid #eee;">
                    <strong>Lucas Araújo</strong><br>
                    <span style="color: #555;">Contador | CRC-BA 046968/O</span><br>
                    <strong>(75) 98120-0125</strong><br>
                </div>
            </body>
        </html>
        """
        
        msg.attach(MIMEText(corpo, 'html'))
        
        for tentativa in range(3):  # 3 tentativas
            try:
                with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=30) as smtp:
                    smtp.login(app.config['EMAIL_USER'], app.config['EMAIL_PASS'])
                    smtp.send_message(msg)
                    print(f"E-mail enviado com sucesso para {destinatario}")
                    return True
            except smtplib.SMTPException as e:
                print(f"Tentativa {tentativa + 1} falhou para {destinatario}: {str(e)}")
                if tentativa == 2:  # Última tentativa
                    return False
                time.sleep(5)  # Espera 5 segundos antes de tentar novamente
                
    except Exception as e:
        print(f"Erro crítico ao enviar e-mail para {destinatario}: {str(e)}")
        return False
@app.route('/testar_email')
def testar_email():
    try:
        with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=30) as smtp:
            smtp.login(app.config['EMAIL_USER'], app.config['EMAIL_PASS'])
            return "Conexão SMTP bem-sucedida!"
    except Exception as e:
        return f"Falha na conexão SMTP: {str(e)}"
    
def enviar_mensagem_whatsapp(numero, mensagem, empresa):
    """Função para envio simples de WhatsApp (sem arquivos)"""
    try:
        # Formatar número (remover tudo que não é dígito e garantir código do país)
        numero_limpo = ''.join(filter(str.isdigit, numero))
        if not numero_limpo.startswith('55'):
            numero_limpo = '55' + numero_limpo

        # Montar mensagem completa
        mensagem_completa = f"""*Olá, {empresa}* 👋

{mensagem}

Atenciosamente,
Lucas Araújo dos Santos
Contador | CRC-BA 046968/O
(75) 98120-0125"""

        # Payload para API Node.js
        payload = {
            'number': numero_limpo,
            'message': mensagem_completa,
            'files': []  # Sem arquivos
        }

        # Enviar para servidor WhatsApp
        response = requests.post(
            f'{WHATSAPP_SERVER_URL}/send-message',
            json=payload,
            timeout=30
        )

        if response.status_code == 200:
            print(f"WhatsApp enviado com sucesso para {numero}")
            return True
        else:
            print(f"Erro no servidor WhatsApp para {numero}: {response.text}")
            return False

    except requests.exceptions.RequestException as e:
        print(f"Erro de conexão com servidor WhatsApp para {numero}: {e}")
        return False
    except Exception as e:
        print(f"Erro inesperado para {numero}: {e}")
        return False
    
@app.route('/alterar_status_documento', methods=['POST'])
def alterar_status_documento():
    try:
        data = request.get_json()
        print("Dados recebidos:", data)  # Para depuração
        
        empresa_id = data['empresa_id']
        competencia = data['competencia']
        categoria = data['categoria']
        status = data['status']  # 'presente' ou 'ausente'
        
        # Verifica se já existe um documento para esta combinação
        documento = Arquivo.query.filter_by(
            empresa_id=empresa_id,
            competencia=competencia,
            categoria=categoria
        ).first()
        
        if status == 'presente' and not documento:
            # Cria um registro fictício (sem arquivo real)
            novo_arquivo = Arquivo(
                nome=f"Verificação_{categoria}_{competencia}",
                caminho="",  # Caminho vazio para documentos fictícios
                competencia=competencia,
                vencimento="01/" + competencia,  # Data fictícia
                categoria=categoria,
                empresa_id=empresa_id,
                enviado=False
            )
            db.session.add(novo_arquivo)
            db.session.commit()
            return jsonify({'success': True, 'novo_icone': '✅'})
        
        elif status == 'ausente' and documento:
            # Remove o documento
            db.session.delete(documento)
            db.session.commit()
            return jsonify({'success': True, 'novo_icone': '❌'})
        
        # Se o status já está correto, apenas retorna sucesso
        return jsonify({
            'success': True,
            'novo_icone': '✅' if documento else '❌'
        })
    
    except Exception as e:
        print("Erro na rota alterar_status_documento:", str(e))
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/upload', methods=['GET', 'POST'])
def upload():
    if request.method == 'POST':
        empresa_id = request.form['empresa']
        competencia = request.form['competencia']
        
        # Obter os arrays de dados
        arquivos = request.files.getlist('arquivos')
        nomes_arquivos = request.form.getlist('arquivos_nomes[]')
        categorias = request.form.getlist('categorias[]')
        vencimentos = request.form.getlist('vencimentos[]')
        outras_categorias = request.form.getlist('outrocategoria[]')
        
        # Verificar se todos os arrays têm o mesmo tamanho
        if len(arquivos) != len(nomes_arquivos) or len(arquivos) != len(categorias) or len(arquivos) != len(vencimentos):
            flash('Erro no processamento dos arquivos. Por favor, tente novamente.', 'danger')
            return redirect(url_for('upload'))
        
        for i in range(len(arquivos)):
            arquivo = arquivos[i]
            if arquivo.filename != '':
                # Processar categoria
                categoria = categorias[i]
                if categoria == 'Outros' and i < len(outras_categorias):
                    categoria = outras_categorias[i] or 'Outros'
                
                # Salvar arquivo
                filename = secure_filename(nomes_arquivos[i])
                upload_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                arquivo.save(upload_path)
                
                # Criar registro no banco de dados
                novo_arquivo = Arquivo(
                    nome=filename,
                    caminho=upload_path,
                    competencia=competencia,
                    vencimento=vencimentos[i],
                    categoria=categoria,
                    empresa_id=empresa_id
                )
                db.session.add(novo_arquivo)
        
        db.session.commit()
        flash('Arquivo(s) enviado(s) com sucesso!', 'success')
        return redirect(url_for('dashboard'))
    
    empresas = Empresa.query.all()
    categorias = ['Simples Nacional', 'Honorários', 'Contracheque', 'Parcelamentos', 'FGTS', 
                 'INSS', 'Rescisão', 'Férias', 'Aviso Prévio', 'Outros', 'Folha de Pagamento', 'Nota Fiscal']
    return render_template('upload.html', empresas=empresas, categorias=categorias)

@app.route('/selecionar_competencia', methods=['GET', 'POST'])
def selecionar_competencia():
    if request.method == 'POST':
        competencia = request.form['competencia']
        return redirect(url_for('verificar_documentos') + f'?competencia={competencia}')
    return render_template('selecionar_competencia.html')

@app.route('/verificar_documentos')
def verificar_documentos(competencia=None):
    competencia = competencia or request.args.get('competencia')
    
    if not competencia:
        flash('Por favor, informe uma competência no formato MM/AAAA', 'danger')
        return redirect(url_for('dashboard'))
    
    empresas = Empresa.query.all()
    
    # Lista de categorias que queremos verificar
    categorias = ['Honorários', 'Contracheque', 'FGTS', 'INSS', 'Simples Nacional']
    
    # Preparar dados para a tabela
    dados_empresas = []
    for empresa in empresas:
        empresa_data = {
            'id': empresa.id,
            'razao_social': empresa.razao_social,
            'documentos': {}
        }
        
        for categoria in categorias:
            # Verificar se existe documento para esta empresa, competência e categoria
            documento = Arquivo.query.filter_by(
                empresa_id=empresa.id,
                competencia=competencia,
                categoria=categoria
            ).first()
            
            empresa_data['documentos'][categoria] = '✅' if documento else '❌'
        
        dados_empresas.append(empresa_data)
    
    # Verificar se há documentos processados na sessão
    documentos_processados = session.get('documentos_processados', {})
    
    return render_template(
        'verificar_documentos.html',
        competencia=competencia,
        empresas=dados_empresas,
        categorias=categorias,
        documentos_processados=documentos_processados  # Passar explicitamente
    )

@app.route('/envio', methods=['GET', 'POST'])
def envio():
    competencia = request.args.get('competencia', '')
    if request.method == 'POST':
        arquivos_ids = request.form.getlist('arquivos')
        mensagem = request.form['mensagem']
        assunto_personalizado = request.form['assunto']
        competencia = request.form.get('competencia', '')
        enviar_email = 'enviar_email' in request.form
        enviar_whatsapp = 'enviar_whatsapp' in request.form
        
        arquivos = Arquivo.query.filter(
            Arquivo.id.in_(arquivos_ids),
            Arquivo.caminho != ""  # Só permite envio de arquivos reais
        ).all()
        
        if not arquivos:
            flash('Nenhum arquivo válido selecionado!', 'danger')
            return redirect(url_for('envio'))
        
        # Verificar se todos os arquivos são da mesma empresa
        empresas_ids = set(arq.empresa_id for arq in arquivos)
        if len(empresas_ids) > 1:
            flash('Selecione arquivos de apenas uma empresa por envio!', 'danger')
            return redirect(url_for('envio'))
        
        empresa = arquivos[0].empresa
        success = True
        
        if enviar_email:
            if not enviar_por_email(
                destinatario=empresa.email,
                mensagem=mensagem,
                arquivos=arquivos,
                assunto_personalizado=assunto_personalizado,
                competencia=competencia
            ):
                success = False
                flash('Erro ao enviar e-mail!', 'danger')
        
        if enviar_whatsapp:
            whatsapp_result = enviar_por_whatsapp(empresa.whatsapp, mensagem, arquivos)
            # CORREÇÃO: Verificar corretamente o retorno do WhatsApp
            if isinstance(whatsapp_result, dict):
                if whatsapp_result.get('success'):
                    # WhatsApp enviado com sucesso via API
                    pass
                else:
                    success = False
                    flash(f'Erro ao enviar WhatsApp: {whatsapp_result.get("message", "Erro desconhecido")}', 'danger')
            else:
                # Caso a função retorne False diretamente
                success = False
                flash('Erro ao enviar WhatsApp!', 'danger')
        
        if success:
            # Marcar como enviado
            for arquivo in arquivos:
                arquivo.enviado = True
            db.session.commit()
            flash('Arquivo(s) enviado(s) com sucesso!', 'success')
        
        return redirect(url_for('dashboard'))
    
    # GET - Agrupar arquivos por empresa
    arquivos_nao_enviados = Arquivo.query.filter(
        Arquivo.enviado == False,
        Arquivo.caminho != "",  # Ignora documentos de verificação
    ).order_by(Arquivo.empresa_id, Arquivo.vencimento).all()

    empresas_dict = {}
    for arquivo in arquivos_nao_enviados:
        if arquivo.empresa_id not in empresas_dict:
            empresas_dict[arquivo.empresa_id] = {
                'empresa': arquivo.empresa,
                'arquivos': []
            }
        empresas_dict[arquivo.empresa_id]['arquivos'].append(arquivo)
    
    return render_template('envio.html', empresas_dict=empresas_dict, competencia=competencia)

@app.route('/download/<int:id>')
def download(id):
    arquivo = Arquivo.query.get_or_404(id)
    return send_from_directory(app.config['UPLOAD_FOLDER'], os.path.basename(arquivo.caminho), as_attachment=True)

@app.route('/excluir_arquivo/<int:id>', methods=['DELETE'])
def excluir_arquivo(id):
    try:
        arquivo = Arquivo.query.get_or_404(id)
        
        # Excluir o arquivo físico do sistema de arquivos
        if os.path.exists(arquivo.caminho):
            os.remove(arquivo.caminho)
        
        # Excluir o registro do banco de dados
        db.session.delete(arquivo)
        db.session.commit()
        
        return jsonify({'success': True, 'message': 'Arquivo excluído com sucesso!'})
    
    except Exception as e:
        db.session.rollback()
        print(f"Erro ao excluir arquivo: {str(e)}")
        return jsonify({'success': False, 'message': f'Erro ao excluir arquivo: {str(e)}'}), 500
    
# Funções auxiliares
def enviar_por_email(destinatario, mensagem, arquivos, assunto_personalizado, competencia):
    msg = MIMEMultipart()
    msg['From'] = app.config['EMAIL_USER']
    msg['To'] = destinatario
    
    # Assunto personalizado (inclui competência apenas se não estiver vazia)
    assunto = assunto_personalizado
    if competencia and competencia.strip():
        assunto += f" - Competência: {competencia}"
    
    msg['Subject'] = assunto
    
    # Corpo do e-mail (sem repetir o assunto)
    html = f"""
    <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <div style="background-color: #f8f9fa; padding: 15px; border-radius: 5px; margin-bottom: 20px;">
                    <p>{mensagem}</p>
                </div>
                
                <h3 style="color: #2c3e50; border-bottom: 1px solid #eee; padding-bottom: 10px;">Documentos enviados:</h3>
                <table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
                    <thead>
                        <tr style="background-color: #f8f9fa;">
                            <th style="padding: 10px; text-align: left; border-bottom: 1px solid #ddd;">Documento</th>
                            <th style="padding: 10px; text-align: left; border-bottom: 1px solid #ddd;">Categoria</th>
                            <th style="padding: 10px; text-align: left; border-bottom: 1px solid #ddd;">Vencimento</th>
                            <th style="padding: 10px; text-align: left; border-bottom: 1px solid #ddd;">Competência</th>
                        </tr>
                    </thead>
                    <tbody>
    """
    
    for arquivo in sorted(arquivos, key=lambda x: x.vencimento):
        html += f"""
                        <tr>
                            <td style="padding: 10px; border-bottom: 1px solid #ddd;">{arquivo.nome}</td>
                            <td style="padding: 10px; border-bottom: 1px solid #ddd;">{arquivo.categoria}</td>
                            <td style="padding: 10px; border-bottom: 1px solid #ddd;">{arquivo.vencimento}</td>
                            <td style="padding: 10px; border-bottom: 1px solid #ddd;">{arquivo.competencia}</td>
                        </tr>
        """
    
    html += f"""
                    </tbody>
                </table>
                
                <div style="margin-top: 30px; padding-top: 20px; border-top: 1px solid #eee;">
                    <p>Atenciosamente,</p>
                    <p><strong>Lucas Araújo dos Santos</strong></p>
                    <p><strong>Contador | CRC-BA 046968/O</strong></p>
                </div>
            </div>
        </body>
    </html>
    """
    
    msg.attach(MIMEText(html, 'html'))
    
    # Anexar arquivos
    for arquivo in arquivos:
        with open(arquivo.caminho, 'rb') as f:
            part = MIMEBase('application', 'octet-stream')
            part.set_payload(f.read())
            encoders.encode_base64(part)
            part.add_header('Content-Disposition', f'attachment; filename="{arquivo.nome}"')
            msg.attach(part)
    
    # Enviar e-mail
    try:
        with smtplib.SMTP_SSL('smtp.gmail.com', 465) as smtp:
            smtp.login(app.config['EMAIL_USER'], app.config['EMAIL_PASS'])
            smtp.send_message(msg)
        return True
    except Exception as e:
        print(f"Erro ao enviar e-mail: {e}")
        return False

import requests

def verificar_mensagens_agendadas():
    """Verifica e envia mensagens agendadas"""
    with app.app_context():
        try:
            agora = datetime.now()
            print(f"⏰ Verificando mensagens agendadas em: {agora}")
            
            mensagens = MensagemAgendada.query.filter(
                MensagemAgendada.data_proximo_envio <= agora,
                MensagemAgendada.ativo == True
            ).all()
            
            print(f"📨 Encontradas {len(mensagens)} mensagens para enviar")
            
            for mensagem in mensagens:
                try:
                    print(f"🔄 Processando mensagem: {mensagem.titulo} - Tipo: {mensagem.tipo_envio}")
                    print(f"   Data programada: {mensagem.data_proximo_envio}")
                    print(f"   Agora: {agora}")
                    
                    if mensagem.tipo_envio == 'documentos':
                        print("   📎 Tipo: Documentos")
                        # Lógica para envio de documentos
                        enviar_mensagem_agendada_documentos(mensagem)
                    else:
                        print("   💬 Tipo: Mensagem Simples")
                        # Lógica para mensagens simples
                        enviar_mensagem_agendada_simples(mensagem)
                    
                    # Atualizar data do próximo envio se for recorrente
                    if mensagem.recorrencia != 'unico':
                        nova_data = calcular_proximo_envio(agora, mensagem.recorrencia)
                        mensagem.data_proximo_envio = nova_data
                        mensagem.ultimo_envio = agora
                        print(f"   🔄 Próximo envio agendado para: {nova_data}")
                    else:
                        mensagem.ativo = False
                        mensagem.ultimo_envio = agora
                        print("   ✅ Mensagem única desativada após envio")
                    
                    db.session.commit()
                    print(f"   ✅ Mensagem {mensagem.id} processada com sucesso")
                    
                except Exception as e:
                    print(f"❌ Erro ao processar mensagem {mensagem.id}: {str(e)}")
                    import traceback
                    traceback.print_exc()
                    db.session.rollback()
                    continue
                    
            if len(mensagens) == 0:
                print("📭 Nenhuma mensagem para enviar no momento")
                
        except Exception as e:
            print(f"❌ Erro geral na verificação de mensagens agendadas: {str(e)}")
            import traceback
            traceback.print_exc()

scheduler = BackgroundScheduler()
scheduler.add_job(
    func=verificar_mensagens_agendadas,
    trigger=CronTrigger(minute='*/5'),  # Executar a cada 5 minutos
    id='verificar_mensagens_agendadas',
    name='Verificar mensagens agendadas a cada 5 minutos',
    replace_existing=True
)
scheduler.start()

def enviar_por_whatsapp(numero, mensagem, arquivos):
    try:
        # Formatar número (remover tudo que não é dígito e garantir código do país)
        numero_limpo = ''.join(filter(str.isdigit, numero))
        if not numero_limpo.startswith('55'):
            numero_limpo = '55' + numero_limpo

        # Gerar lista de arquivos organizada por vencimento
        lista_arquivos = "\n".join(
            f"• {arq.nome} ({arq.categoria}, Venc: {arq.vencimento})"
            for arq in sorted(arquivos, key=lambda x: x.vencimento)
        )

        # Montar mensagem completa
        mensagem_completa = f"""*📄 Olá!* 

{mensagem}

*Arquivos enviados:*
{lista_arquivos}

_Esses arquivos também foram enviados por e-mail_

Atenciosamente,
Lucas Araújo"""

        # Preparar lista de arquivos para envio
        files_to_send = []
        for arquivo in arquivos:
            files_to_send.append({
                'path': arquivo.caminho,
                'caption': f"{arquivo.nome} ({arquivo.categoria}, Venc: {arquivo.vencimento})"
            })

        # Payload para API Node.js
        payload = {
            'number': numero_limpo,
            'message': mensagem_completa,  # agora vai com assinatura e lista
            'files': files_to_send
        }

        # Enviar para servidor WhatsApp
        response = requests.post(
            f'{WHATSAPP_SERVER_URL}/send-message',
            json=payload,
            timeout=30
        )

        if response.status_code == 200:
            return {'success': True, 'message': 'Mensagem enviada com sucesso!'}
        else:
            print(f"Erro no servidor WhatsApp: {response.text}")
            return {'success': False, 'message': 'Erro ao enviar mensagem'}

    except requests.exceptions.RequestException as e:
        print(f"Erro de conexão com servidor WhatsApp: {e}")
        return {'success': False, 'message': 'Servidor WhatsApp indisponível'}
    except Exception as e:
        print(f"Erro inesperado: {e}")
        return {'success': False, 'message': str(e)}


@app.route('/whatsapp_status')
def whatsapp_status():
    try:
        response = requests.get(f'{WHATSAPP_SERVER_URL}/status', timeout=5)
        return jsonify(response.json())
    except:
        return jsonify({'status': 'disconnected', 'error': 'Servidor WhatsApp offline'})

def iniciar_agendador():
    """Inicia o agendador para verificar tarefas recorrentes"""
    scheduler = BackgroundScheduler()
    scheduler.add_job(
        func=verificar_tarefas_recorrentes,
        trigger=IntervalTrigger(hours=1),  # Verifica a cada hora
        id='verificar_tarefas_recorrentes',
        name='Verificar tarefas recorrentes a cada hora',
        replace_existing=True
    )
    scheduler.start()
    print("🔄 Agendador de tarefas recorrentes iniciado")

# Iniciar o agendador quando a aplicação iniciar
with app.app_context():
    iniciar_agendador()

if __name__ == '__main__':
    try:
        with app.app_context():
            db.create_all()
            if not os.path.exists(app.config['UPLOAD_FOLDER']):
                os.makedirs(app.config['UPLOAD_FOLDER'])
        port = int(os.environ.get('PORT', 5000))
        app.run(host='0.0.0.0', port=port, debug=False)  # debug=False em produção
    except Exception as e:
        print(f"Erro ao iniciar aplicação: {e}")