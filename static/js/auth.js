/**
 * Mostrar u ocultar el texto de un campo de contraseña.
 * @param {string} fieldId - ID del input de tipo password.
 * @param {HTMLElement} iconElement - Elemento del icono al que se le hace clic.
 */
function togglePasswordVisibility(fieldId, iconElement) {
    const passwordInput = document.getElementById(fieldId);
    if (!passwordInput) return;

    if (passwordInput.type === "password") {
        passwordInput.type = "text";
        iconElement.classList.remove("fa-eye-slash");
        iconElement.classList.add("fa-eye");
    } else {
        passwordInput.type = "password";
        iconElement.classList.remove("fa-eye");
        iconElement.classList.add("fa-eye-slash");
    }
}

// Registro de eventos al cargar el DOM
document.addEventListener("DOMContentLoaded", () => {
    
    // --- VALIDACIÓN DE REGISTRO ---
    const registerForm = document.getElementById("register-form");
    if (registerForm) {
        registerForm.addEventListener("submit", (event) => {
            let isValid = true;
            
            // Obtener inputs y spans de error
            const nombre = document.getElementById("nombre");
            const apellido = document.getElementById("apellido");
            const email = document.getElementById("email");
            const username = document.getElementById("username");
            const password = document.getElementById("password");
            const confirmPassword = document.getElementById("confirm_password");

            // Limpiar errores previos
            document.querySelectorAll(".error-feedback").forEach(el => el.textContent = "");

            // 1. Validar Nombre
            if (!nombre.value.trim()) {
                showError("nombre", "El nombre es obligatorio.");
                isValid = false;
            }

            // 2. Validar Apellido
            if (!apellido.value.trim()) {
                showError("apellido", "El apellido es obligatorio.");
                isValid = false;
            }

            // 3. Validar Correo Electrónico
            const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
            if (!email.value.trim()) {
                showError("email", "El correo electrónico es obligatorio.");
                isValid = false;
            } else if (!emailRegex.test(email.value.trim())) {
                showError("email", "Por favor ingresa un correo electrónico válido.");
                isValid = false;
            }

            // 4. Validar Nombre de Usuario
            if (!username.value.trim()) {
                showError("username", "El nombre de usuario es obligatorio.");
                isValid = false;
            } else if (username.value.trim().length < 4) {
                showError("username", "El usuario debe tener al menos 4 caracteres.");
                isValid = false;
            }

            // 5. Validar Contraseña
            if (!password.value) {
                showError("password", "La contraseña es obligatoria.");
                isValid = false;
            } else if (password.value.length < 8) {
                showError("password", "La contraseña debe tener al menos 8 caracteres.");
                isValid = false;
            }

            // 6. Validar Confirmar Contraseña
            if (!confirmPassword.value) {
                showError("confirm_password", "Por favor confirma tu contraseña.");
                isValid = false;
            } else if (password.value !== confirmPassword.value) {
                showError("confirm_password", "Las contraseñas no coinciden.");
                isValid = false;
            }

            // Si alguna validación falla, cancela el envío
            if (!isValid) {
                event.preventDefault();
            }
        });
    }

    // --- VALIDACIÓN DE INICIO DE SESIÓN ---
    const loginForm = document.getElementById("login-form");
    if (loginForm) {
        loginForm.addEventListener("submit", (event) => {
            let isValid = true;
            
            const usernameOrEmail = document.getElementById("username_or_email");
            const password = document.getElementById("password");

            // Limpiar errores previos
            document.querySelectorAll(".error-feedback").forEach(el => el.textContent = "");

            // 1. Validar Identificador
            if (!usernameOrEmail.value.trim()) {
                showError("username_or_email", "Ingresa tu usuario o correo electrónico.");
                isValid = false;
            }

            // 2. Validar Contraseña
            if (!password.value) {
                showError("password", "Ingresa tu contraseña.");
                isValid = false;
            }

            // Si falla la validación, cancela el envío
            if (!isValid) {
                event.preventDefault();
            }
        });
    }
});

/**
 * Muestra el mensaje de error debajo del input correspondiente.
 * @param {string} inputId - ID del input donde ocurre el error.
 * @param {string} message - Mensaje explicativo del error.
 */
function showError(inputId, message) {
    const errorSpan = document.getElementById(`error-${inputId}`);
    if (errorSpan) {
        errorSpan.textContent = message;
    }
}
