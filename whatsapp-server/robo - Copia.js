const qrcode = require('qrcode-terminal'); 
const QRCode = require('qrcode');
const { Client, Buttons, List, MessageMedia, LocalAuth } = require('whatsapp-web.js');
const express = require('express');
const cors = require('cors');
const app = express();
const port = 3000;

app.use(cors());
app.use(express.json());

let qrCodeImage = null; // Armazena o QR Code em base64 para exibir no navegador

const client = new Client({
    authStrategy: new LocalAuth({
        dataPath: path.join(process.cwd(), 'session')
    }),
    puppeteer: {
        headless: true,
        args: ['--no-sandbox', '--disable-setuid-sandbox']
    }
});

client.on('qr', async (qr) => {
    qrcode.generate(qr, { small: true }); // continua mostrando no terminal
    console.log('QR Code gerado. Escaneie com o WhatsApp.');

    // Gera QR em imagem base64 para exibir via navegador
    qrCodeImage = await QRCode.toDataURL(qr);
});

client.on('ready', () => {
    console.log('Tudo certo! WhatsApp conectado.');
    qrCodeImage = null; // remove QR após conexão
});

client.initialize();

// Rota inicial - mostra QR Code se disponível
app.get('/', (req, res) => {
    if (qrCodeImage) {
        res.send(`
            <h1>📲 Escaneie o QR Code para conectar</h1>
            <img src="${qrCodeImage}" alt="QR Code do WhatsApp" />
            <p>Abra o WhatsApp no celular > Dispositivos Conectados > Conectar dispositivo</p>
        `);
    } else {
        res.send(`
            <h1>🚀 Servidor WhatsApp rodando!</h1>
            <p>Status da conexão: <a href="/status">/status</a></p>
        `);
    }
});

// Rota para enviar mensagens com documentos
app.post('/send-message', async (req, res) => {
    try {
        const { number, message, files } = req.body;
        
        // Formatar número
        let numeroFormatado = number.replace(/\D/g, '');
        if (!numeroFormatado.startsWith('55')) {
            numeroFormatado = '55' + numeroFormatado;
        }
        const chatId = numeroFormatado + '@c.us';
        
        // Enviar mensagem de texto
        await client.sendMessage(chatId, message);
        
        // Enviar arquivos se houver
        if (files && files.length > 0) {
            for (const file of files) {
                const media = MessageMedia.fromFilePath(file.path);
                await client.sendMessage(chatId, media, { caption: file.caption });
                await new Promise(resolve => setTimeout(resolve, 1000)); // delay
            }
        }
        
        res.json({ success: true, message: 'Mensagem enviada com sucesso!' });
    } catch (error) {
        console.error('Erro ao enviar mensagem:', error);
        res.status(500).json({ success: false, message: error.message });
    }
});

// Rota para verificar status da conexão
app.get('/status', (req, res) => {
    res.json({ 
        status: client.info ? 'connected' : 'disconnected',
        ready: client.info ? client.info.wid : null
    });
});

app.listen(port, () => {
    console.log(`Servidor WhatsApp rodando em http://127.0.0.1:${port}`);
});
