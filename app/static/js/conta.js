(() => {
    "use strict";

    function iniciar() {
        const raiz = document.getElementById("minhaConta");

        if (!raiz || raiz.dataset.iniciado) {
            return;
        }

        raiz.dataset.iniciado = "true";

        const $ = id => raiz.querySelector(`#${id}`);

        const API = "/api/conta";

        let usuario = null;
        let csrf = "";
        let ocupado = false;
        let bloqueado = false;

        function aviso(id, texto, erro = false) {
            const elemento = $(id);

            elemento.textContent = texto;
            elemento.hidden = !texto;
            elemento.dataset.erro = String(erro);
        }

        async function api(
            rota,
            metodo = "GET",
            dados
        ) {
            const headers = {
                Accept: "application/json"
            };

            if (dados) {
                headers["Content-Type"] = "application/json";
                headers["X-CSRF-Token"] = csrf;
            }

            const resposta = await fetch(API + rota, {
                method: metodo,
                headers,
                credentials: "same-origin",
                cache: "no-store",

                ...(dados
                    ? {
                        body: JSON.stringify(dados)
                    }
                    : {})
            });

            if (
                resposta.status === 401 ||
                resposta.redirected
            ) {
                bloqueado = true;

                $("contaConteudo").hidden = true;

                aviso(
                    "contaEstado",
                    "Sua sessão expirou. Entre novamente no sistema.",
                    true
                );

                throw new Error(
                    "Sua sessão expirou. Entre novamente no sistema."
                );
            }

            const json = (
                resposta.headers.get("content-type") || ""
            ).includes("application/json");

            const resultado = json
                ? await resposta.json()
                : {};

            if (!resposta.ok) {
                if (resposta.status === 403) {
                    bloqueado = true;

                    aviso(
                        "contaEstado",
                        "Recarregue a página antes de tentar salvar novamente.",
                        true
                    );

                    $("contaRecarregar").hidden = false;
                }

                const detalhe = resultado.detail;

                const mensagem = Array.isArray(detalhe)
                    ? detalhe.map(item => item.msg).join("; ")
                    : typeof detalhe === "string"
                        ? detalhe
                        : "Não foi possível concluir a operação.";

                throw new Error(mensagem);
            }

            if (!json) {
                throw new Error(
                    "Resposta inválida do servidor."
                );
            }

            if (resultado.csrf_token) {
                csrf = resultado.csrf_token;
            }

            return resultado;
        }

        function preencher(dados) {
            usuario = dados;

            $("contaNome").value = dados.nome || "";
            $("contaEmail").value = dados.email || "";

            $("contaNomeExibido").textContent =
                dados.nome || "Sua conta";

            $("contaEmailExibido").textContent =
                dados.email || "";

            $("contaAvatar").textContent = (
                dados.nome || "U"
            )
                .trim()
                .split(/\s+/)
                .slice(0, 2)
                .map(nome => nome[0] || "")
                .join("")
                .toUpperCase();

            $("contaVerificacao").hidden =
                dados.email_verificado !== false;

            $("contaEmailVerificacao").value =
                dados.email || "";
        }

        async function carregar() {
            $("contaRecarregar").hidden = true;

            aviso(
                "contaEstado",
                "Carregando sua conta…"
            );

            try {
                const dados = await api("/sessao");

                preencher(dados.usuario);

                const caminho = dados.recuperar_senha_url;

                const valido =
                    typeof caminho === "string" &&
                    caminho.startsWith("/") &&
                    !caminho.startsWith("//") &&
                    !caminho.includes("\\") &&
                    !/[\u0000-\u001f]/.test(caminho);

                $("contaRecuperacao").hidden = !valido;

                if (valido) {
                    $("contaRecuperarLink").setAttribute(
                        "href",
                        caminho
                    );
                }

                bloqueado = false;

                $("contaPerfilCampos").disabled = false;
                $("contaSenhaCampos").disabled = false;
                $("contaConteudo").hidden = false;

                aviso("contaEstado", "");

            } catch (erro) {
                $("contaConteudo").hidden = true;

                aviso(
                    "contaEstado",
                    erro instanceof TypeError
                        ? "Não foi possível conectar ao servidor."
                        : erro.message,
                    true
                );

                $("contaRecarregar").hidden = false;
            }
        }

        async function salvar(tipo) {
            if (ocupado || bloqueado) {
                return;
            }

            const perfil = tipo === "Perfil";

            const mensagem = `conta${tipo}Mensagem`;

            const dados = perfil
                ? {
                    nome: $("contaNome").value.trim(),

                    email: $("contaEmail").value
                        .trim()
                        .toLowerCase(),

                    senha_atual: $("contaSenhaPerfil").value
                }
                : {
                    senha_atual: $("contaSenhaAtual").value,

                    nova_senha: $("contaNovaSenha").value,

                    confirmar_senha:
                        $("contaConfirmarSenha").value
                };

            if (perfil && !dados.nome) {
                aviso(
                    mensagem,
                    "Informe seu nome.",
                    true
                );

                return;
            }

            if (!perfil) {
                if (
                    dados.nova_senha !==
                    dados.confirmar_senha
                ) {
                    aviso(
                        mensagem,
                        "A confirmação da senha não confere.",
                        true
                    );

                    return;
                }

                const tamanho = new TextEncoder()
                    .encode(dados.nova_senha)
                    .length;

                if (tamanho > 72) {
                    aviso(
                        mensagem,
                        "A senha deve ter no máximo 72 bytes. " +
                        "Acentos podem ocupar mais de um byte.",
                        true
                    );

                    return;
                }
            }

            ocupado = true;

            $("contaPerfilCampos").disabled = true;
            $("contaSenhaCampos").disabled = true;

            aviso(
                mensagem,
                "Salvando…"
            );

            try {
                const resultado = await api(
                    perfil ? "/perfil" : "/senha",
                    "PUT",
                    dados
                );

                if (perfil) {
                    preencher(resultado.usuario);
                }

                aviso(
                    mensagem,
                    resultado.mensagem
                );

            } catch (erro) {
                aviso(
                    mensagem,
                    erro instanceof TypeError
                        ? "Não foi possível confirmar o resultado. " +
                          "Recarregue a página antes de tentar novamente."
                        : erro.message,
                    true
                );

            } finally {
                raiz.querySelectorAll(
                    'input[type="password"], input[data-senha]'
                ).forEach(campo => {
                    campo.value = "";
                    campo.type = "password";
                });

                raiz.querySelectorAll(
                    "[data-ver-senha]"
                ).forEach(botao => {
                    botao.setAttribute(
                        "aria-pressed",
                        "false"
                    );

                    botao.setAttribute(
                        "aria-label",
                        "Mostrar senha"
                    );
                });

                ocupado = false;

                $("contaPerfilCampos").disabled = bloqueado;
                $("contaSenhaCampos").disabled = bloqueado;
            }
        }

        raiz.querySelectorAll(
            "[data-ver-senha]"
        ).forEach(botao => {
            const campo = $(botao.dataset.verSenha);

            campo.dataset.senha = "true";

            botao.addEventListener("click", () => {
                const mostrar = campo.type === "password";

                campo.type = mostrar
                    ? "text"
                    : "password";

                botao.setAttribute(
                    "aria-label",
                    mostrar
                        ? "Ocultar senha"
                        : "Mostrar senha"
                );

                botao.setAttribute(
                    "aria-pressed",
                    String(mostrar)
                );
            });
        });

        $("contaPerfilForm").addEventListener(
            "submit",
            evento => {
                evento.preventDefault();
                salvar("Perfil");
            }
        );

        $("contaSenhaForm").addEventListener(
            "submit",
            evento => {
                evento.preventDefault();
                salvar("Senha");
            }
        );

        $("contaCancelar").addEventListener(
            "click",
            () => {
                preencher(usuario);

                $("contaSenhaPerfil").value = "";

                aviso(
                    "contaPerfilMensagem",
                    ""
                );
            }
        );

        $("contaRecarregar").addEventListener(
            "click",
            carregar
        );

        carregar();
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            iniciar
        );
    } else {
        iniciar();
    }

    document.addEventListener(
        "pageshow",
        iniciar
    );

    window.addEventListener(
        "pageshow",
        iniciar
    );
})();