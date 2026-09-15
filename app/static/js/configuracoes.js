document.addEventListener("DOMContentLoaded", () => {
    const API = {
        usuario: "/api/usuario",
        configuracoes: "/api/dashboard/configuracoes"
    };

    carregarUsuario();

    async function carregarUsuario() {

        try {

            const response = await fetch(API.usuario);

            if (!response.ok) {

                console.warn(
                    "Endpoint de usuário ainda não disponível."
                );

                return;

            }

            const usuario = await response.json();

            const nome =document.getElementById("nomeUsuario");
            const email = document.getElementById("emailUsuario");


            if (nome) {
                nome.value =
                    usuario.nome || "";
            }


            if (email) {
                email.value =
                    usuario.email || "";
            }


        } catch (erro) {

            console.error(
                "Erro ao carregar usuário:",
                erro
            );

        }

    }

    const salvarPerfil =
        document.getElementById(
            "salvarPerfil"
        );


    if (salvarPerfil) {

        salvarPerfil.addEventListener(
            "click",
            salvarDadosPerfil
        );

    }

    async function salvarDadosPerfil() {

        const nome = document.getElementById("nomeUsuario")?.value;

        const email = document.getElementById("emailUsuario")?.value;


        try {

            const response =
                await fetch(
                    API.usuario,
                    {
                        method: "PUT",

                        headers: {
                            "Content-Type":
                                "application/json"
                        },

                        body: JSON.stringify({

                            nome: nome,

                            email: email

                        })

                    }
                );


            if (!response.ok) {

                throw new Error(
                    "Não foi possível salvar o perfil."
                );

            }


            mostrarMensagem(
                "Perfil atualizado com sucesso."
            );


        } catch (erro) {

            console.error(erro);


            mostrarMensagem(
                "Não foi possível salvar as alterações."
            );

        }

    }

    const configuracoes =
        [

            "processamentoAutomatico",

            "gerarRelatorio",

            "notificacoes"

        ];


    configuracoes.forEach(id => {

        const elemento = document.getElementById(id);


        if (!elemento) return;


        elemento.addEventListener(
            "change",
            () => salvarConfiguracao(
                id,
                elemento.checked
            )
        );

    });


    async function salvarConfiguracao(
        nome,
        valor
    ) {

        try {

            const response =
                await fetch(
                    API.configuracoes,
                    {
                        method: "PUT",

                        headers: {
                            "Content-Type":
                                "application/json"
                        },

                        body: JSON.stringify({

                            configuracao: nome,

                            valor: valor

                        })

                    }
                );

            if (!response.ok) {

                console.warn(
                    "Endpoint de configurações ainda não disponível."
                );

                return;

            }

            console.log(
                `Configuração ${nome} atualizada:`,
                valor
            );


        } catch (erro) {

            console.error(
                "Erro ao salvar configuração:",
                erro
            );

        }

    }

    function mostrarMensagem(texto) {
        alert(texto);

    }

});