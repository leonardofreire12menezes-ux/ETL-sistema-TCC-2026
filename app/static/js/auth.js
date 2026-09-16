document.addEventListener("DOMContentLoaded", () => {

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

                button.setAttribute(
                    "aria-label",
                    "Ocultar senha"
                );

            } else {

                input.type = "password";

                icon.classList.remove("fa-eye-slash");

                icon.classList.add("fa-eye");

                button.setAttribute(
                    "aria-label",
                    "Mostrar senha"
                );

            }

        });

    });

});