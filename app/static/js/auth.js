document.addEventListener("DOMContentLoaded", () => {

    console.log("AUTH.JS carregado com sucesso");

    const toggles = document.querySelectorAll(".password-toggle");

    toggles.forEach(button => {

        button.addEventListener("click", () => {

            const targetId = button.dataset.target;

            const input = document.getElementById(targetId);

            if (!input) {
                return;
            }

            const icon = button.querySelector("i");

            if (input.type === "password") {

                input.type = "text";

                icon.classList.remove("fa-eye");
                icon.classList.add("fa-eye-slash");

                button.setAttribute("aria-label", "Ocultar senha");

            } else {

                input.type = "password";

                icon.classList.remove("fa-eye-slash");
                icon.classList.add("fa-eye");

                button.setAttribute("aria-label", "Mostrar senha");

            }

        });

    });

    const senha = document.getElementById("senha");
    const confirmarSenha = document.getElementById("confirmarSenha");
    const passwordMatch = document.getElementById("passwordMatch");
    const registroForm = document.getElementById("registroForm");


    // Se não estiver na tela de cadastro,
    // não executa o validador.
    if (!senha || !confirmarSenha) {
        return;
    }

    function atualizarRegra(id, valida) {

        const regra = document.getElementById(id);

        if (!regra) {
            return;
        }

        const icone = regra.querySelector("i");

        if (valida) {

            regra.classList.add("valid");

            regra.classList.remove("invalid");

            icone.classList.remove("fa-circle-xmark");

            icone.classList.add("fa-circle-check");

        } else {

            regra.classList.add("invalid");

            regra.classList.remove("valid");

            icone.classList.remove("fa-circle-check");

            icone.classList.add("fa-circle-xmark");

        }

    }

    function validarSenha() {
        const valor = senha.value;

        const tamanhoValido = valor.length >= 8;
        const maiuscula =/[A-Z]/.test(valor);
        const minuscula = /[a-z]/.test(valor);
        const numero = /[0-9]/.test(valor);
        const especial = /[^A-Za-z0-9]/.test(valor);


        atualizarRegra("ruleLength",tamanhoValido);
        atualizarRegra("ruleUpper", maiuscula);
        atualizarRegra("ruleLower", minuscula);
        atualizarRegra("ruleNumber", numero);
        atualizarRegra("ruleSpecial",especial);


        return (
            tamanhoValido &&
            maiuscula &&
            minuscula &&
            numero &&
            especial
        );

    }

    function verificarConfirmacao() {

        const senhaPrincipal = senha.value;

        const senhaConfirmacao = confirmarSenha.value;


        if (!senhaConfirmacao) {

            passwordMatch.textContent = "";

            passwordMatch.classList.remove("valid", "invalid");

            return false;
        }


        if (senhaPrincipal === senhaConfirmacao) {

            passwordMatch.textContent = "As senhas coincidem.";

            passwordMatch.classList.add("valid");

            passwordMatch.classList.remove("invalid");

            return true;

        } else {

            passwordMatch.textContent = "As senhas não coincidem.";

            passwordMatch.classList.add("invalid");

            passwordMatch.classList.remove("valid");

            return false;

        }

    }

    senha.addEventListener("input", () => {
            validarSenha();

            verificarConfirmacao();

        }
    );


    confirmarSenha.addEventListener("input", () => {
            verificarConfirmacao();

        }
    );

    registroForm.addEventListener("submit", (event) => {
        const senhaValida = validarSenha();

        const confirmacaoValida = verificarConfirmacao();

            if ( !senhaValida || !confirmacaoValida) {

                event.preventDefault();

                console.log("Cadastro bloqueado: senha inválida.");

            }

        }
    );

});