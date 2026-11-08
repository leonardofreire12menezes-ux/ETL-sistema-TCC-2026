(() => {
    "use strict";

    function iniciarConfiguracoes() {
        const raiz = document.getElementById("configuracoes");

        if (!raiz || raiz.dataset.inicializado === "true") {
            return;
        }

        raiz.dataset.inicializado = "true";

        const API = "/api/dashboard/configuracoes";
        const $ = id => document.getElementById(id);
        const numeroBR = new Intl.NumberFormat("pt-BR");
        const TAMANHO = 10;

        const estado = {
            csrf: "",
            usuario: null,
            alvo: null,
            exclusao: null,
            atualizando: false,
            usuarios: {
                pagina: 1,
                paginas: 1,
                q: "",
                itens: [],
                ocupado: false
            },
            relatorios: {
                pagina: 1,
                paginas: 1,
                q: "",
                itens: [],
                ocupado: false
            }
        };

        function aviso(texto, erro = false, id = "configMensagem") {
            const elemento = $(id);

            elemento.textContent = texto;
            elemento.hidden = !texto;
            elemento.dataset.tipo = erro ? "erro" : "sucesso";
        }

        function formatarData(valor) {
            if (!valor) {
                return "Não informado";
            }

            const data = new Date(valor);

            return Number.isNaN(data.getTime())
                ? "Não informado"
                : data.toLocaleString("pt-BR");
        }

        function bloquearTela() {
            $("configConteudo").hidden = true;

            raiz.querySelectorAll("dialog[open]").forEach(dialogo => {
                dialogo.close();
            });
        }

        async function api(rota, metodo = "GET", corpo) {
            const headers = {
                Accept: "application/json"
            };

            if (metodo !== "GET") {
                headers["Content-Type"] = "application/json";
                headers["X-CSRF-Token"] = estado.csrf;
            }

            const controlador = new AbortController();
            const timer = metodo === "GET"
                ? setTimeout(() => controlador.abort(), 20000)
                : null;

            try {
                const resposta = await fetch(API + rota, {
                    method: metodo,
                    headers,
                    credentials: "same-origin",
                    cache: "no-store",
                    signal: controlador.signal,
                    ...(corpo === undefined
                        ? {}
                        : { body: JSON.stringify(corpo) })
                });

                const json = (
                    resposta.headers.get("content-type") || ""
                ).includes("application/json");

                if (resposta.status === 401 || resposta.redirected) {
                    bloquearTela();
                    throw new Error(
                        "Sua sessão expirou. Entre novamente no sistema."
                    );
                }

                if (resposta.status === 204 && resposta.ok) {
                    return {};
                }

                const dados = json ? await resposta.json() : {};

                if (!resposta.ok) {
                    const detalhe = dados.detail;
                    const mensagem = Array.isArray(detalhe)
                        ? detalhe.map(item => item.msg).join("; ")
                        : typeof detalhe === "string"
                            ? detalhe
                            : resposta.status === 403
                                ? "Você não tem permissão para executar esta ação."
                                : resposta.status === 404
                                    ? "Registro ou rota administrativa não encontrado."
                                    : resposta.status === 405
                                        ? "Esta operação ainda não está disponível no backend."
                                        : `Não foi possível concluir a operação (HTTP ${resposta.status}).`;

                    throw new Error(mensagem);
                }

                if (!json) {
                    throw new Error(
                        "A API não retornou JSON. Verifique as rotas administrativas."
                    );
                }

                if (dados.csrf_token) {
                    estado.csrf = dados.csrf_token;
                }

                return dados;
            } catch (erro) {
                if (erro.name === "AbortError") {
                    throw new Error(
                        "O servidor demorou para responder. Tente atualizar os dados."
                    );
                }

                if (erro instanceof TypeError) {
                    throw new Error(
                        metodo === "GET"
                            ? "Não foi possível consultar o servidor."
                            : "Não foi possível confirmar o resultado. Atualize os dados antes de repetir a ação."
                    );
                }

                throw erro;
            } finally {
                if (timer !== null) {
                    clearTimeout(timer);
                }
            }
        }

        async function executar(botao, acao, mensagem = "configMensagem") {
            if (botao.disabled) {
                return;
            }

            botao.disabled = true;

            try {
                await acao();
            } catch (erro) {
                aviso(erro.message, true, mensagem);
            } finally {
                botao.disabled = false;
            }
        }

        function preencherPerfil(usuario) {
            estado.usuario = usuario;
            $("nomeUsuario").value = usuario.nome || "";
            $("emailUsuario").value = usuario.email || "";

            $("cfgEmailStatus").textContent =
                usuario.email_verificado === true
                    ? "E-mail verificado."
                    : usuario.email_verificado === false
                        ? "E-mail ainda não verificado."
                        : "";
        }

        async function carregarResumo() {
            const resumo = await api("/resumo");

            const campos = {
                cfgTotalUsuarios: "usuarios",
                cfgTotalAtivos: "ativos",
                cfgTotalAdmins: "administradores",
                cfgTotalRelatorios: "relatorios"
            };

            for (const chave of Object.values(campos)) {
                if (!Number.isInteger(resumo[chave]) || resumo[chave] < 0) {
                    throw new Error("Resumo administrativo inválido.");
                }
            }

            for (const [id, chave] of Object.entries(campos)) {
                $(id).textContent = numeroBR.format(resumo[chave]);
            }
        }

        function celula(texto) {
            const elemento = document.createElement("td");
            elemento.textContent = texto ?? "—";
            return elemento;
        }

        function dupla(titulo, detalhe) {
            const elemento = document.createElement("td");
            const nome = document.createElement("strong");
            const descricao = document.createElement("small");

            nome.textContent = titulo || "Não informado";
            descricao.textContent = detalhe || "";

            elemento.append(nome, descricao);

            return elemento;
        }

        function badge(texto, tipo = "") {
            const elemento = document.createElement("td");
            const etiqueta = document.createElement("span");

            etiqueta.className = "config-badge";
            etiqueta.dataset.tipo = tipo;
            etiqueta.textContent = texto;

            elemento.appendChild(etiqueta);

            return elemento;
        }

        function botaoAcao(texto, classe, acao, desabilitado = false) {
            const botao = document.createElement("button");

            botao.type = "button";
            botao.className = classe;
            botao.textContent = texto;
            botao.disabled = desabilitado;

            botao.addEventListener("click", () => {
                executar(botao, acao);
            });

            return botao;
        }

        function mensagemTabela(id, texto) {
            const linha = document.createElement("tr");
            const elemento = celula(texto);

            elemento.colSpan = 5;
            elemento.className = "config-empty";

            linha.appendChild(elemento);
            $(id).replaceChildren(linha);
        }

        function propriaConta(usuario) {
            return String(usuario.id) === String(estado.usuario?.id);
        }

        function emProcessamento(relatorio) {
            const status = String(
                relatorio.status_processamento || ""
            ).toLowerCase().trim();

            return [
                "fila",
                "na_fila",
                "em_fila",
                "pendente",
                "processando",
                "em_processamento",
                "em processamento",
                "queued",
                "processing"
            ].includes(status);
        }

        function renderUsuarios(itens) {
            if (!itens.length) {
                mensagemTabela("cfgUsuarios", "Nenhum usuário encontrado.");
                return;
            }

            const fragmento = document.createDocumentFragment();

            itens.forEach(usuario => {
                const linha = document.createElement("tr");
                const acoes = document.createElement("td");
                const grupo = document.createElement("div");
                const propria = propriaConta(usuario);

                grupo.className = "config-row-actions";

                const editar = botaoAcao(
                    propria ? "Sua conta" : "Editar acesso",
                    "cfg-secondary",
                    async () => abrirUsuario(usuario),
                    propria
                );

                const excluir = botaoAcao(
                    "Excluir",
                    "cfg-danger",
                    async () => abrirExclusaoUsuario(usuario),
                    propria
                );

                if (propria) {
                    editar.title = "Altere seus dados na aba Minha conta.";
                    excluir.title = "Você não pode excluir a própria conta.";
                }

                grupo.append(editar, excluir);
                acoes.appendChild(grupo);

                linha.append(
                    dupla(
                        `${usuario.nome || "Sem nome"}${propria ? " · Você" : ""}`,
                        usuario.email
                    ),
                    celula(usuario.perfil),
                    badge(
                        usuario.ativo ? "Ativa" : "Desativada",
                        usuario.ativo ? "ativo" : "inativo"
                    ),
                    celula(formatarData(usuario.ultimo_acesso)),
                    acoes
                );

                fragmento.appendChild(linha);
            });

            $("cfgUsuarios").replaceChildren(fragmento);
        }

        function renderRelatorios(itens) {
            if (!itens.length) {
                mensagemTabela("cfgRelatorios", "Nenhum relatório encontrado.");
                return;
            }

            const fragmento = document.createDocumentFragment();

            itens.forEach(relatorio => {
                const linha = document.createElement("tr");
                const acoes = document.createElement("td");
                const processando = emProcessamento(relatorio);

                const excluir = botaoAcao(
                    "Excluir",
                    "cfg-danger",
                    async () => abrirExclusaoRelatorio(relatorio.id),
                    processando
                );

                if (processando) {
                    excluir.title = "Aguarde o término do processamento.";
                }

                linha.append(
                    dupla(
                        relatorio.empresa,
                        relatorio.nome_arquivo
                    ),
                    celula(relatorio.ano_referencia),
                    badge(
                        relatorio.status_processamento || "Não informado",
                        processando ? "processando" : ""
                    ),
                    celula(formatarData(relatorio.data_upload))
                );

                acoes.appendChild(excluir);
                linha.appendChild(acoes);
                fragmento.appendChild(linha);
            });

            $("cfgRelatorios").replaceChildren(fragmento);
        }

        function validarLista(dados) {
            if (
                !Array.isArray(dados.itens) ||
                !Number.isInteger(dados.total) ||
                dados.total < 0
            ) {
                throw new Error("Lista administrativa inválida.");
            }
        }

        function configurarPaginacao(tipo) {
            const lista = estado[tipo];

            $(tipo + "Anterior").disabled =
                lista.ocupado || lista.pagina <= 1;

            $(tipo + "Proxima").disabled =
                lista.ocupado || lista.pagina >= lista.paginas;
        }

        async function listar(tipo) {
            const lista = estado[tipo];

            if (lista.ocupado) {
                return;
            }

            lista.ocupado = true;

            const sufixo = tipo === "usuarios" ? "Usuarios" : "Relatorios";
            const tabela = "cfg" + sufixo;
            const formulario = $("buscar" + sufixo);

            formulario.querySelectorAll("button").forEach(botao => {
                botao.disabled = true;
            });

            configurarPaginacao(tipo);
            mensagemTabela(tabela, "Carregando registros…");

            $(tipo + "Mensagem").textContent = "";
            $(tipo + "Pagina").textContent = "Carregando…";

            try {
                const parametros = new URLSearchParams({
                    pagina: String(lista.pagina),
                    tamanho: String(TAMANHO),
                    q: lista.q
                });

                let dados = await api(`/${tipo}?${parametros}`);
                validarLista(dados);

                let paginas = Math.max(1, Math.ceil(dados.total / TAMANHO));

                if (lista.pagina > paginas) {
                    lista.pagina = paginas;
                    parametros.set("pagina", String(paginas));

                    dados = await api(`/${tipo}?${parametros}`);
                    validarLista(dados);

                    paginas = Math.max(1, Math.ceil(dados.total / TAMANHO));
                }

                lista.itens = dados.itens;
                lista.paginas = paginas;

                if (tipo === "usuarios") {
                    renderUsuarios(dados.itens);
                } else {
                    renderRelatorios(dados.itens);
                }

                $(tipo + "Pagina").textContent =
                    `Página ${lista.pagina} de ${paginas} · ` +
                    `${numeroBR.format(dados.total)} registros`;
            } catch (erro) {
                lista.itens = [];
                mensagemTabela(tabela, "Não foi possível carregar os registros.");
                $(tipo + "Mensagem").textContent = erro.message;
                $(tipo + "Pagina").textContent = "Consulta indisponível";
                throw erro;
            } finally {
                lista.ocupado = false;

                formulario.querySelectorAll("button").forEach(botao => {
                    botao.disabled = false;
                });

                configurarPaginacao(tipo);
            }
        }

        async function atualizarDados(mensagem = "") {
            if (estado.atualizando) {
                return;
            }

            estado.atualizando = true;
            $("atualizarConfig").disabled = true;

            try {
                const resultados = await Promise.allSettled([
                    carregarResumo(),
                    listar("usuarios"),
                    listar("relatorios")
                ]);

                const erros = resultados
                    .filter(resultado => resultado.status === "rejected")
                    .map(resultado => resultado.reason.message);

                if (erros.length) {
                    aviso(
                        `${mensagem ? mensagem + " " : ""}` +
                        "Alguns dados não foram atualizados: " +
                        [...new Set(erros)].join(" "),
                        true
                    );
                } else {
                    aviso(mensagem || "Dados administrativos atualizados.");
                }
            } finally {
                estado.atualizando = false;
                $("atualizarConfig").disabled = false;
            }
        }

        function abrirUsuario(usuario) {
            estado.alvo = usuario;

            $("usuarioSelecionado").textContent =
                `${usuario.nome} · ${usuario.email}`;

            $("perfilSelecionado").value = usuario.perfil;
            $("usuarioAtivo").checked = usuario.ativo === true;

            aviso("", false, "usuarioDialogMensagem");
            $("dialogUsuario").showModal();
        }

        function prepararExclusao(dados) {
            estado.exclusao = dados;

            $("tituloDialogExcluir").textContent = dados.titulo;
            $("excluirNome").textContent = dados.nome;
            $("excluirDescricao").textContent = dados.descricao;
            $("textoConfirmacao").textContent = dados.confirmacao;
            $("confirmacaoExcluir").value = "";
            $("confirmarExclusao").disabled = true;

            $("excluirImpacto").replaceChildren();

            dados.impacto.forEach(texto => {
                const item = document.createElement("li");
                item.textContent = texto;
                $("excluirImpacto").appendChild(item);
            });

            aviso("", false, "excluirDialogMensagem");

            $("dialogExcluir").showModal();
            $("confirmacaoExcluir").focus();
        }

        function abrirExclusaoUsuario(usuario) {
            if (propriaConta(usuario)) {
                throw new Error("Você não pode excluir a própria conta.");
            }

            prepararExclusao({
                tipo: "usuarios",
                id: usuario.id,
                titulo: "Excluir usuário",
                nome: `${usuario.nome} · ${usuario.email}`,
                descricao: "A conta será removida permanentemente do sistema.",
                confirmacao: `EXCLUIR USUARIO ${usuario.id}`,
                impacto: [
                    "O usuário perderá o acesso ao sistema.",
                    "Esta ação não pode ser desfeita."
                ]
            });
        }

        async function abrirExclusaoRelatorio(id) {
            const dados = await api(
                `/relatorios/${encodeURIComponent(id)}/exclusao`
            );

            if (
                dados.id == null ||
                typeof dados.confirmacao !== "string" ||
                !dados.confirmacao.trim() ||
                !dados.contagens
            ) {
                throw new Error("A prévia de exclusão do relatório é inválida.");
            }

            const nomes = {
                emissoes: "Emissões",
                linhagens: "Linhagens",
                alertas: "Alertas",
                logs_etl: "Logs do ETL"
            };

            const impacto = Object.entries(nomes)
                .filter(([chave]) =>
                    Number.isInteger(dados.contagens[chave])
                )
                .map(([chave, nome]) =>
                    `${nome}: ${numeroBR.format(dados.contagens[chave])}`
                );

            prepararExclusao({
                tipo: "relatorios",
                id: dados.id,
                versao: dados.versao,
                titulo: "Excluir relatório",
                nome: dados.nome_arquivo,
                descricao:
                    "O relatório e os registros vinculados serão removidos " +
                    "do banco. Conforme o fluxo atual, a empresa e o PDF físico são preservados.",
                confirmacao: dados.confirmacao,
                impacto
            });
        }

        function dialogOcupado(id, ocupado) {
            const dialogo = $(id);

            dialogo.dataset.salvando = String(ocupado);

            dialogo.querySelectorAll(
                "input, select, button[data-fechar]"
            ).forEach(elemento => {
                elemento.disabled = ocupado;
            });
        }

        function exclusaoConfirmada() {
            return Boolean(
                estado.exclusao &&
                $("confirmacaoExcluir").value === estado.exclusao.confirmacao
            );
        }

        raiz.querySelectorAll("[data-painel]").forEach(botao => {
            botao.addEventListener("click", () => {
                raiz.querySelectorAll("[data-painel]").forEach(item => {
                    item.setAttribute(
                        "aria-pressed",
                        String(item === botao)
                    );
                });

                raiz.querySelectorAll("[data-secao]").forEach(secao => {
                    secao.hidden =
                        secao.dataset.secao !== botao.dataset.painel;
                });
            });
        });

        raiz.querySelectorAll("[data-fechar]").forEach(botao => {
            botao.addEventListener("click", () => {
                const dialogo = $(botao.dataset.fechar);

                if (dialogo.dataset.salvando !== "true") {
                    dialogo.close();
                }
            });
        });

        ["dialogUsuario", "dialogExcluir"].forEach(id => {
            $(id).addEventListener("cancel", evento => {
                if ($(id).dataset.salvando === "true") {
                    evento.preventDefault();
                }
            });
        });

        $("dialogUsuario").addEventListener("close", () => {
            estado.alvo = null;
        });

        $("dialogExcluir").addEventListener("close", () => {
            estado.exclusao = null;
            $("confirmacaoExcluir").value = "";
            $("confirmarExclusao").disabled = true;
        });

        $("formPerfil").addEventListener("submit", evento => {
            evento.preventDefault();

            executar($("salvarPerfil"), async () => {
                const nome = $("nomeUsuario").value.trim();
                const email = $("emailUsuario").value.trim();

                if (!nome || !email) {
                    throw new Error("Informe o nome e o e-mail.");
                }

                const resposta = await api("/perfil", "PUT", {
                    nome,
                    email,
                    senha_atual: $("senhaPerfil").value
                });

                preencherPerfil(resposta.usuario);
                $("senhaPerfil").value = "";

                await atualizarDados(
                    resposta.mensagem || "Perfil atualizado."
                );
            });
        });

        $("formSenha").addEventListener("submit", evento => {
            evento.preventDefault();

            executar($("alterarSenha"), async () => {
                const nova = $("novaSenha").value;
                const confirmacao = $("confirmarSenha").value;

                if (nova !== confirmacao) {
                    throw new Error("A confirmação da senha não confere.");
                }

                if (nova.length < 8) {
                    throw new Error("A nova senha deve ter pelo menos 8 caracteres.");
                }

                if (new TextEncoder().encode(nova).length > 72) {
                    throw new Error("A senha excede o limite de 72 bytes.");
                }

                const resposta = await api("/senha", "PUT", {
                    senha_atual: $("senhaAtual").value,
                    nova_senha: nova,
                    confirmar_senha: confirmacao
                });

                $("formSenha").reset();
                $("senhaPerfil").value = "";

                aviso(resposta.mensagem || "Senha atualizada.");
            });
        });

        $("formUsuario").addEventListener("submit", evento => {
            evento.preventDefault();

            executar($("salvarAcesso"), async () => {
                const usuario = estado.alvo;

                if (!usuario || propriaConta(usuario)) {
                    throw new Error("Selecione outra conta para editar.");
                }

                const perfil = $("perfilSelecionado").value;
                const ativo = $("usuarioAtivo").checked;

                if (!perfil) {
                    throw new Error("Selecione um perfil.");
                }

                dialogOcupado("dialogUsuario", true);

                let resposta;

                try {
                    resposta = await api(
                        `/usuarios/${encodeURIComponent(usuario.id)}`,
                        "PATCH",
                        { perfil, ativo }
                    );
                } finally {
                    dialogOcupado("dialogUsuario", false);
                }

                $("dialogUsuario").close();

                await atualizarDados(
                    resposta.mensagem || "Acesso atualizado."
                );
            }, "usuarioDialogMensagem");
        });

        $("confirmacaoExcluir").addEventListener("input", () => {
            $("confirmarExclusao").disabled = !exclusaoConfirmada();
        });

        $("formExcluir").addEventListener("submit", evento => {
            evento.preventDefault();

            const botao = $("confirmarExclusao");

            executar(botao, async () => {
                if (!exclusaoConfirmada()) {
                    throw new Error("Digite o texto de confirmação corretamente.");
                }

                const alvo = estado.exclusao;
                const corpo = {
                    confirmacao: $("confirmacaoExcluir").value
                };

                if (alvo.versao !== undefined) {
                    corpo.versao = alvo.versao;
                }

                dialogOcupado("dialogExcluir", true);

                let resposta;

                try {
                    resposta = await api(
                        `/${alvo.tipo}/${encodeURIComponent(alvo.id)}`,
                        "DELETE",
                        corpo
                    );
                } finally {
                    dialogOcupado("dialogExcluir", false);
                }

                $("dialogExcluir").close();

                await atualizarDados(
                    resposta.mensagem ||
                    (alvo.tipo === "usuarios"
                        ? "Usuário excluído."
                        : "Relatório excluído.")
                );
            }, "excluirDialogMensagem").finally(() => {
                botao.disabled = !exclusaoConfirmada();
            });
        });

        ["usuarios", "relatorios"].forEach(tipo => {
            const sufixo = tipo === "usuarios" ? "Usuarios" : "Relatorios";

            $("buscar" + sufixo).addEventListener("submit", evento => {
                evento.preventDefault();

                if (estado[tipo].ocupado) {
                    return;
                }

                estado[tipo].q = $("filtro" + sufixo).value.trim();
                estado[tipo].pagina = 1;

                listar(tipo).catch(erro => aviso(erro.message, true));
            });

            raiz.querySelector(`[data-limpar="${tipo}"]`)
                .addEventListener("click", () => {
                    if (estado[tipo].ocupado) {
                        return;
                    }

                    $("filtro" + sufixo).value = "";
                    estado[tipo].q = "";
                    estado[tipo].pagina = 1;

                    listar(tipo).catch(erro => aviso(erro.message, true));
                });

            [
                ["Anterior", -1],
                ["Proxima", 1]
            ].forEach(([direcao, incremento]) => {
                $(tipo + direcao).addEventListener("click", () => {
                    const lista = estado[tipo];

                    if (lista.ocupado) {
                        return;
                    }

                    lista.pagina = Math.min(
                        lista.paginas,
                        Math.max(1, lista.pagina + incremento)
                    );

                    listar(tipo).catch(erro => aviso(erro.message, true));
                });
            });
        });

        $("atualizarConfig").addEventListener("click", () => {
            atualizarDados().catch(erro => aviso(erro.message, true));
        });

        async function iniciar() {
            try {
                const sessao = await api("/sessao");

                if (!sessao.usuario || !sessao.csrf_token) {
                    throw new Error("Sessão administrativa inválida.");
                }

                estado.csrf = sessao.csrf_token;
                preencherPerfil(sessao.usuario);

                $("configConteudo").hidden = false;

                await atualizarDados("Dados administrativos carregados.");
            } catch (erro) {
                bloquearTela();
                aviso(erro.message, true);
            }
        }

        iniciar();
    }

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            iniciarConfiguracoes,
            { once: true }
        );
    } else {
        iniciarConfiguracoes();
    }
})();