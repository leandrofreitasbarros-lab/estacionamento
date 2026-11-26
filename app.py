import sqlite3
from datetime import datetime
import math
import re
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DB_NAME = "estacionamento.db"

def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS precos (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            valor_hora REAL NOT NULL,
            valor_diaria REAL NOT NULL
        )
    ''')
    cursor.execute('INSERT OR IGNORE INTO precos (id, valor_hora, valor_diaria) VALUES (1, 10.00, 50.00)')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vagas (
            id INTEGER PRIMARY KEY,
            numero TEXT NOT NULL,
            tipo TEXT NOT NULL,
            ocupada INTEGER DEFAULT 0
        )
    ''')
    cursor.execute('SELECT COUNT(*) FROM vagas')
    if cursor.fetchone()[0] == 0:
        for i in range(1, 6):
            cursor.execute('INSERT INTO vagas (numero, tipo, ocupada) VALUES (?, ?, 0)', (f'P-{i:02d}', 'Preferencial'))
        for i in range(1, 11):
            cursor.execute('INSERT INTO vagas (numero, tipo, ocupada) VALUES (?, ?, 0)', (f'N-{i:02d}', 'Normal'))

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            sobrenome TEXT NOT NULL,
            cpf TEXT UNIQUE NOT NULL,
            telefone TEXT UNIQUE NOT NULL,
            data_cadastro TEXT NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS veiculos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER NOT NULL,
            placa TEXT UNIQUE NOT NULL,
            modelo_marca TEXT NOT NULL,
            cor TEXT NOT NULL,
            tipo TEXT NOT NULL,
            ano INTEGER NOT NULL,
            data_cadastro TEXT NOT NULL,
            FOREIGN KEY (cliente_id) REFERENCES clientes (id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movimentacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            veiculo_id INTEGER NOT NULL,
            vaga_id INTEGER NOT NULL,
            tipo_cobranca TEXT NOT NULL,
            entrada TEXT NOT NULL,
            saida TEXT,
            valor_pago REAL,
            status TEXT DEFAULT 'Ativo',
            FOREIGN KEY (veiculo_id) REFERENCES veiculos (id),
            FOREIGN KEY (vaga_id) REFERENCES vagas (id)
        )
    ''')

    conn.commit()
    conn.close()

def validar_cpf(cpf):
    cpf = re.sub(r'\D', '', cpf)
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    
    soma = sum(int(cpf[i]) * (10 - i) for i in range(9))
    digito1 = (soma * 10) % 11
    if digito1 == 10: digito1 = 0
    if digito1 != int(cpf[9]): return False
        
    soma = sum(int(cpf[i]) * (11 - i) for i in range(10))
    digito2 = (soma * 10) % 11
    if digito2 == 10: digito2 = 0
    if digito2 != int(cpf[10]): return False
        
    return True

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/dados', methods=['GET'])
def get_dados():
    conn = get_db()
    vagas = [dict(row) for row in conn.execute('SELECT * FROM vagas').fetchall()]
    precos = dict(conn.execute('SELECT * FROM precos WHERE id = 1').fetchone())
    clientes = [dict(row) for row in conn.execute('SELECT * FROM clientes ORDER BY id DESC').fetchall()]
    
    veiculos = [dict(row) for row in conn.execute('''
        SELECT v.*, c.nome || ' ' || c.sobrenome as cliente_nome, c.cpf 
        FROM veiculos v 
        JOIN clientes c ON v.cliente_id = c.id 
        ORDER BY v.id DESC
    ''').fetchall()]

    ativos = [dict(row) for row in conn.execute('''
        SELECT m.*, v.placa, v.modelo_marca, v.cor, vg.numero as vaga_numero, vg.tipo as vaga_tipo,
               c.nome || ' ' || c.sobrenome as cliente_nome
        FROM movimentacoes m
        JOIN veiculos v ON m.veiculo_id = v.id
        JOIN vagas vg ON m.vaga_id = vg.id
        JOIN clientes c ON v.cliente_id = c.id
        WHERE m.status = 'Ativo'
    ''').fetchall()]

    historico = [dict(row) for row in conn.execute('''
        SELECT m.*, v.placa, v.modelo_marca, vg.numero as vaga_numero,
               c.nome || ' ' || c.sobrenome as cliente_nome
        FROM movimentacoes m
        JOIN veiculos v ON m.veiculo_id = v.id
        JOIN vagas vg ON m.vaga_id = vg.id
        JOIN clientes c ON v.cliente_id = c.id
        WHERE m.status = 'Finalizado'
        ORDER BY m.saida DESC
    ''').fetchall()]

    conn.close()
    return jsonify({
        'vagas': vagas,
        'precos': precos,
        'clientes': clientes,
        'veiculos': veiculos,
        'ativos': ativos,
        'historico': historico
    })

@app.route('/api/precos', methods=['POST'])
def atualizar_precos():
    data = request.json
    conn = get_db()
    conn.execute('UPDATE precos SET valor_hora = ?, valor_diaria = ? WHERE id = 1',
                 (float(data['valor_hora']), float(data['valor_diaria'])))
    conn.commit()
    conn.close()
    return jsonify({'mensagem': 'Preços atualizados com sucesso!'})

# --- CADASTRO UNIFICADO DE CLIENTE E VEÍCULO ---
@app.route('/api/cliente-veiculo', methods=['POST'])
def cadastrar_cliente_veiculo():
    data = request.json
    
    # Dados do Cliente
    nome = data.get('nome', '').strip()
    sobrenome = data.get('sobrenome', '').strip()
    cpf = re.sub(r'\D', '', data.get('cpf', ''))
    telefone = re.sub(r'\D', '', data.get('telefone', ''))

    # Dados do Veículo
    placa = data.get('placa', '').strip().upper()
    modelo_marca = data.get('modelo_marca', '').strip()
    cor = data.get('cor', '').strip()
    tipo = data.get('tipo', '').strip()
    try:
        ano = int(data.get('ano', 0))
    except ValueError:
        return jsonify({'erro': 'Ano do veículo inválido.'}), 400

    # Validações
    if not nome or not re.match(r"^[A-Za-zÀ-ÿ\s'-]{2,50}$", nome):
        return jsonify({'erro': 'Nome inválido.'}), 400
    if not sobrenome or not re.match(r"^[A-Za-zÀ-ÿ\s'-]{2,50}$", sobrenome):
        return jsonify({'erro': 'Sobrenome inválido.'}), 400
    if not validar_cpf(cpf):
        return jsonify({'erro': 'CPF inválido.'}), 400
    if len(telefone) not in (10, 11):
        return jsonify({'erro': 'Telefone inválido.'}), 400
    if not placa or not modelo_marca:
        return jsonify({'erro': 'Preencha os dados obrigatórios do veículo.'}), 400

    agora = datetime.now().strftime('%d/%m/%Y %H:%M:%S')
    conn = get_db()
    
    try:
        # Inicia transação para garantir que ambos sejam salvos ou rejeitados juntos
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO clientes (nome, sobrenome, cpf, telefone, data_cadastro)
            VALUES (?, ?, ?, ?, ?)
        ''', (nome, sobrenome, cpf, telefone, agora))
        
        cliente_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO veiculos (cliente_id, placa, modelo_marca, cor, tipo, ano, data_cadastro)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (cliente_id, placa, modelo_marca, cor, tipo, ano, agora))

        conn.commit()
        return jsonify({'mensagem': 'Cliente e veículo cadastrados com sucesso!'})

    except sqlite3.IntegrityError as e:
        conn.rollback()
        msg = str(e)
        if 'cpf' in msg:
            return jsonify({'erro': 'Este CPF já está cadastrado no sistema.'}), 400
        elif 'telefone' in msg:
            return jsonify({'erro': 'Este número de telefone já está cadastrado.'}), 400
        elif 'placa' in msg:
            return jsonify({'erro': 'Esta placa de veículo já está cadastrada.'}), 400
        else:
            return jsonify({'erro': 'Erro de duplicidade no banco de dados.'}), 400
    finally:
        conn.close()

# --- MOVIMENTAÇÃO ---
@app.route('/api/entrada', methods=['POST'])
def registrar_entrada():
    data = request.json
    agora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn = get_db()
    
    ativo = conn.execute("SELECT id FROM movimentacoes WHERE veiculo_id = ? AND status = 'Ativo'", (data['veiculo_id'],)).fetchone()
    if ativo:
        conn.close()
        return jsonify({'erro': 'Este veículo já está estacionado!'}), 400

    conn.execute('''
        INSERT INTO movimentacoes (veiculo_id, vaga_id, tipo_cobranca, entrada, status)
        VALUES (?, ?, ?, ?, 'Ativo')
    ''', (data['veiculo_id'], data['vaga_id'], data['tipo_cobranca'], agora))
    
    conn.execute('UPDATE vagas SET ocupada = 1 WHERE id = ?', (data['vaga_id'],))
    conn.commit()
    conn.close()
    return jsonify({'mensagem': 'Entrada registrada com sucesso!'})

@app.route('/api/saida/<int:mov_id>', methods=['POST'])
def registrar_saida(mov_id):
    conn = get_db()
    mov = conn.execute('SELECT * FROM movimentacoes WHERE id = ?', (mov_id,)).fetchone()
    precos = conn.execute('SELECT * FROM precos WHERE id = 1').fetchone()
    
    entrada_dt = datetime.strptime(mov['entrada'], '%Y-%m-%d %H:%M:%S')
    saida_dt = datetime.now()
    saida_str = saida_dt.strftime('%Y-%m-%d %H:%M:%S')
    diferenca_segundos = (saida_dt - entrada_dt).total_seconds()
    
    if mov['tipo_cobranca'] == 'Diaria':
        dias = max(1, math.ceil(diferenca_segundos / 86400))
        valor_pago = dias * precos['valor_diaria']
    else:
        horas = max(1, math.ceil(diferenca_segundos / 3600))
        valor_pago = horas * precos['valor_hora']

    conn.execute('''
        UPDATE movimentacoes 
        SET saida = ?, valor_pago = ?, status = 'Finalizado' 
        WHERE id = ?
    ''', (saida_str, valor_pago, mov_id))
    
    conn.execute('UPDATE vagas SET ocupada = 0 WHERE id = ?', (mov['vaga_id'],))
    conn.commit()
    conn.close()
    return jsonify({'mensagem': f'Saída registrada! Valor total: R$ {valor_pago:.2f}'})

if __name__ == '__main__':
    init_db()
    app.run(debug=True)