/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-11-27
 * Date de modification : 2026-12-14 (libellés de la refonte P6-12, logique inchangée)
 * Objet : Logique d'inscription / vérification email de la page de souscription
 * ================================================================================
 */

    const FORMULAS = {
        demo: {
            title: "DrainPilot",
            subtitle: "Essai de 14 jours, gratuit et sans engagement.",
            btnText: "Créer mon compte et démarrer l'essai",
            orgLabel: "Organisation",
            orgPlaceholder: "Bureau d'études ou service technique",
            emailLabel: "Adresse e-mail professionnelle",
            emailPlaceholder: "nom@organisme.dz",
            emailHelp: "",
            renderSummary: () => `
                <div class="d-flex justify-content-between align-items-center">
                    <div>
                        <span class="badge bg-dark me-2">Essai Démo</span>
                        <span class="text-muted small">Évaluation 14 jours sans engagement</span>
                    </div>
                    <div class="h5 fw-bold text-dark mb-0">Gratuit</div>
                </div>
            `
        }
    };

    function setFormula(planKey) {
        // P6-02 : la Version Démo est l'unique formule proposée.
        planKey = 'demo';
        document.getElementById('billingPlan').value = planKey;

        document.querySelectorAll('.formula-tab').forEach(tab => tab.classList.remove('active'));
        const activeTab = document.getElementById(`tab-${planKey}`);
        if (activeTab) activeTab.classList.add('active');

        const cfg = FORMULAS[planKey];

        document.getElementById('orderTitle').textContent = "DrainPilot";
        document.getElementById('orderSubtitle').textContent = cfg.subtitle;
        document.getElementById('btnSubmitText').textContent = cfg.btnText;

        document.getElementById('orgLabel').textContent = cfg.orgLabel;
        document.getElementById('orgName').placeholder = cfg.orgPlaceholder;
        document.getElementById('emailLabel').textContent = cfg.emailLabel;
        document.getElementById('email').placeholder = cfg.emailPlaceholder;

        const emailHelp = document.getElementById('emailHelpText');
        if (cfg.emailHelp) {
            emailHelp.textContent = cfg.emailHelp;
            emailHelp.classList.remove('d-none');
        } else {
            emailHelp.classList.add('d-none');
        }

        const summaryBox = document.getElementById('summaryBox');
        summaryBox.className = `summary-box ${planKey}-theme`;
        summaryBox.innerHTML = cfg.renderSummary();
    }

    window.addEventListener('DOMContentLoaded', () => {
        const urlParams = new URLSearchParams(window.location.search);
        setFormula('demo');

        const emailParam = urlParams.get('email');
        if (emailParam) {
            const emailInp = document.getElementById('email');
            if (emailInp) {
                emailInp.value = emailParam;
                document.getElementById('fullName').focus();
            }
        }
    });

    const form = document.getElementById('registerForm');
    const alertBox = document.getElementById('alertBox');
    const alertMsg = document.getElementById('alertMsg');
    const btnSubmit = document.getElementById('btnSubmit');

    // Vérification préventive de l'email au défocus
    const emailInput = document.getElementById('email');
    emailInput.addEventListener('blur', async () => {
        const val = emailInput.value.trim().toLowerCase();
        if (val && val.includes('@') && val.includes('.')) {
            try {
                const resp = await fetch(`/api/v1/auth/check-email?email=${encodeURIComponent(val)}`);
                if (resp.ok) {
                    const res = await resp.json();
                    if (res.exists) {
                        alertMsg.innerHTML = `<i class="fas fa-exclamation-triangle me-1"></i> Cette adresse email est déjà enregistrée. <a href="/login?email=${encodeURIComponent(val)}" class="alert-link fw-bold ms-1">Se connecter directement</a>`;
                        alertBox.classList.remove('d-none');
                    }
                }
            } catch (e) {
                // silencieux
            }
        }
    });

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        alertBox.classList.add('d-none');

        const pwd = document.getElementById('password').value;
        const pwdConfirm = document.getElementById('password_confirm').value;

        if (pwd !== pwdConfirm) {
            alertMsg.innerHTML = '<i class="fas fa-exclamation-circle me-1"></i> Les mots de passe saisis ne sont pas identiques.';
            alertBox.classList.remove('d-none');
            return;
        }

        const plan = document.getElementById('billingPlan').value;
        const orgType = 'bet';

        btnSubmit.disabled = true;
        const originalBtnText = btnSubmit.innerHTML;
        btnSubmit.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Traitement...';

        try {
            const emailVal = document.getElementById('email').value.trim();
            const resp = await fetch('/api/v1/auth/register', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    email: emailVal,
                    password: pwd,
                    full_name: document.getElementById('fullName').value.trim(),
                    org_name: document.getElementById('orgName').value.trim(),
                    billing_plan: plan,
                    org_type: orgType,
                })
            });

            const data = await resp.json();

            if (!resp.ok) {
                const detail = data.detail || 'Erreur lors de la création de la commande';
                if (detail.includes('existe déjà')) {
                    alertMsg.innerHTML = `<i class="fas fa-user-check me-1"></i> Un compte existe déjà pour cette adresse email. <a href="/login?email=${encodeURIComponent(emailVal)}" class="alert-link fw-bold ms-1">Cliquez ici pour vous connecter</a>`;
                    alertBox.classList.remove('d-none');
                    btnSubmit.disabled = false;
                    btnSubmit.innerHTML = originalBtnText;
                    return;
                }
                throw new Error(detail);
            }

            currentRegisteredEmail = emailVal;

            if (data.requires_verification) {
                localStorage.removeItem('swmm_access_token');
                document.cookie = "access_token=; path=/; max-age=0";
                document.getElementById('step-register').classList.add('d-none');
                document.getElementById('step-verify').classList.remove('d-none');
                const formulaNav = document.querySelector('.formula-nav');
                if (formulaNav) formulaNav.classList.add('d-none');
                document.getElementById('orderSubtitle').textContent = "Dernière étape : validation de votre adresse e-mail.";
                document.getElementById('verify-email-display').textContent = emailVal;

                if (data.dev_code) {
                    document.getElementById('devCodeDisplay').textContent = data.dev_code;
                    document.getElementById('devCodeBox').classList.remove('d-none');
                } else {
                    document.getElementById('devCodeBox').classList.add('d-none');
                }
                btnSubmit.disabled = false;
                btnSubmit.innerHTML = originalBtnText;
                setTimeout(() => document.getElementById('activationCode').focus(), 150);
                return;
            }

            if (data.access_token) {
                localStorage.setItem('swmm_access_token', data.access_token);
                document.cookie = `access_token=${data.access_token}; path=/; max-age=604800; SameSite=Lax`;
            }

            window.location.href = '/map';

        } catch (err) {
            alertMsg.textContent = err.message;
            alertBox.classList.remove('d-none');
            btnSubmit.disabled = false;
            btnSubmit.innerHTML = originalBtnText;
        }
    });

    let currentRegisteredEmail = "";

    window.retourFormulaireInscription = function() {
        document.getElementById('step-verify').classList.add('d-none');
        document.getElementById('step-register').classList.remove('d-none');
        const formulaNav = document.querySelector('.formula-nav');
        if (formulaNav) formulaNav.classList.remove('d-none');
        document.getElementById('orderSubtitle').textContent = "Essai de 14 jours, gratuit et sans engagement.";
    };

    window.renvoyerCodeActivation = async function() {
        if (!currentRegisteredEmail) {
            currentRegisteredEmail = document.getElementById('email').value.trim();
        }
        if (!currentRegisteredEmail) return;

        const btnResend = document.getElementById('btnResend');
        btnResend.disabled = true;
        const origResendHtml = btnResend.innerHTML;
        btnResend.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Envoi...';

        try {
            const resp = await fetch('/api/v1/auth/resend-code', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: currentRegisteredEmail })
            });
            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || "Erreur lors du renvoi.");
            }
            if (data.dev_code) {
                document.getElementById('devCodeDisplay').textContent = data.dev_code;
                document.getElementById('devCodeBox').classList.remove('d-none');
            }
            verifyAlertBox.className = "alert alert-success small py-2";
            verifyAlertMsg.innerHTML = '<i class="fas fa-check-circle me-1"></i> Un nouveau code d\'activation (valable 15 minutes) a été envoyé par e-mail.';
            verifyAlertBox.classList.remove('d-none');
            document.getElementById('activationCode').value = '';
            document.getElementById('activationCode').focus();

            let seconds = 30;
            btnResend.innerHTML = `<i class="fas fa-check text-success me-1"></i> Envoyé (${seconds}s)`;
            const timer = setInterval(() => {
                seconds -= 1;
                if (seconds <= 0) {
                    clearInterval(timer);
                    btnResend.disabled = false;
                    btnResend.innerHTML = '<i class="fas fa-redo me-1"></i> Renvoyer un code';
                } else {
                    btnResend.innerHTML = `<i class="fas fa-hourglass-half me-1"></i> Renvoyer (${seconds}s)`;
                }
            }, 1000);
        } catch (e) {
            verifyAlertBox.className = "alert alert-danger small py-2";
            verifyAlertMsg.textContent = 'Erreur lors du renvoi : ' + e.message;
            verifyAlertBox.classList.remove('d-none');
            btnResend.disabled = false;
            btnResend.innerHTML = origResendHtml;
        }
    };

    const verifyForm = document.getElementById('verifyForm');
    const verifyAlertBox = document.getElementById('verifyAlertBox');
    const verifyAlertMsg = document.getElementById('verifyAlertMsg');
    const btnVerifySubmit = document.getElementById('btnVerifySubmit');

    verifyForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        verifyAlertBox.classList.add('d-none');

        const codeVal = document.getElementById('activationCode').value.trim();
        if (!codeVal || codeVal.length < 4) {
            verifyAlertMsg.textContent = "Veuillez saisir le code d'activation reçu.";
            verifyAlertBox.classList.remove('d-none');
            return;
        }

        btnVerifySubmit.disabled = true;
        const origText = btnVerifySubmit.innerHTML;
        btnVerifySubmit.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Vérification...';

        try {
            const resp = await fetch('/api/v1/auth/verify-email', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    email: currentRegisteredEmail,
                    code: codeVal
                })
            });

            const data = await resp.json();
            if (!resp.ok) {
                throw new Error(data.detail || "Code d'activation invalide ou expiré.");
            }

            if (data.access_token) {
                localStorage.setItem('swmm_access_token', data.access_token);
                document.cookie = `access_token=${data.access_token}; path=/; max-age=604800; SameSite=Lax`;
            }

            // Redirection immédiate vers le workspace cartographique
            window.location.href = '/map';

        } catch (err) {
            const isExpired = err.message && err.message.toLowerCase().includes('expiré');
            if (isExpired) {
                verifyAlertBox.className = "alert alert-warning small py-2";
                verifyAlertMsg.innerHTML = `<i class="fas fa-hourglass-end me-1"></i> ${err.message} <button type="button" class="btn btn-sm btn-outline-danger ms-2 py-0 px-2 fw-semibold" onclick="renvoyerCodeActivation()"><i class="fas fa-redo-alt me-1"></i>Renvoyer un nouveau code</button>`;
            } else {
                verifyAlertBox.className = "alert alert-danger small py-2";
                verifyAlertMsg.textContent = err.message;
            }
            verifyAlertBox.classList.remove('d-none');
            btnVerifySubmit.disabled = false;
            btnVerifySubmit.innerHTML = origText;
        }
    });
