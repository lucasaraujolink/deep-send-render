// Máscaras para os campos
document.addEventListener('DOMContentLoaded', function() {
    // Máscara para CNPJ
    const cnpjInput = document.getElementById('cnpj');
    if (cnpjInput) {
        cnpjInput.addEventListener('input', function() {
            let value = this.value.replace(/\D/g, '');
            if (value.length > 2) value = value.substring(0, 2) + '.' + value.substring(2);
            if (value.length > 6) value = value.substring(0, 6) + '.' + value.substring(6);
            if (value.length > 10) value = value.substring(0, 10) + '/' + value.substring(10);
            if (value.length > 15) value = value.substring(0, 15) + '-' + value.substring(15, 17);
            this.value = value;
        });
    }

    // Máscara para competência (MM/AAAA)
    const competenciaInput = document.getElementById('competencia');
    if (competenciaInput) {
        competenciaInput.addEventListener('input', function() {
            let value = this.value.replace(/\D/g, '');
            if (value.length > 2) value = value.substring(0, 2) + '/' + value.substring(2, 6);
            this.value = value;
        });
    }

    // Máscara para vencimento (DD/MM/AAAA)
    const vencimentoInput = document.getElementById('vencimento');
    if (vencimentoInput) {
        vencimentoInput.addEventListener('input', function() {
            let value = this.value.replace(/\D/g, '');
            if (value.length > 2) value = value.substring(0, 2) + '/' + value.substring(2);
            if (value.length > 5) value = value.substring(0, 5) + '/' + value.substring(5, 9);
            this.value = value;
        });
    }

    // Máscara para WhatsApp
    const whatsappInput = document.getElementById('whatsapp');
    if (whatsappInput) {
        whatsappInput.addEventListener('input', function() {
            let value = this.value.replace(/\D/g, '');
            if (value.length > 0) value = '(' + value.substring(0, 2) + ') ' + value.substring(2);
            if (value.length > 10) value = value.substring(0, 10) + '-' + value.substring(10, 15);
            this.value = value;
        });
    }
});