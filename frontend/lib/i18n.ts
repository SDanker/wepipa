export type Lang = "es" | "en";
export const defaultLanguage: Lang = "es";

export function preferredLanguage(locales: readonly string[]): Lang | undefined {
  for (const locale of locales) {
    const language = locale.trim().toLowerCase().split("-")[0];
    if (language === "es" || language === "en") return language;
  }
}

export function requestLanguage(header: string | null): Lang {
  const locales = (header ?? "").split(",")
    .map((entry) => {
      const [locale, ...parameters] = entry.split(";");
      const weight = parameters.find((parameter) => /^\s*q\s*=/i.test(parameter));
      const quality = weight === undefined ? 1 : Number(weight.split("=")[1]);
      return { locale, quality };
    })
    .filter(({ quality }) => quality > 0 && quality <= 1)
    .sort((a, b) => b.quality - a.quality)
    .map(({ locale }) => locale);
  return preferredLanguage(locales) ?? defaultLanguage;
}

const es = {
  mainNav: "Navegación principal", lightTheme: "Activar tema claro", darkTheme: "Activar tema oscuro",
  siteDescription: "Transferencia segura de archivos",
  sendHeading: "Envía tus archivos con un enlace",
  sendDescription: "Sube archivos o carpetas y comparte el enlace de descarga con quien quieras.",
  maxPerTransfer: "Límite por transferencia", deleteWebhook: "Eliminar webhook",
  deleteTransferHelp: "El enlace de descarga dejará de estar disponible.",
  requireEmailVerification: "Requerir verificación de correo", showSender: "Mostrar remitente", minAppVersion: "Versión mínima de la app",
  userRole: "Usuario", adminRole: "Administrador", activeSessions: "Sesiones activas",
  expirationClamped: "El vencimiento se ajustó a la duración máxima permitida.",
  illegal: "Contenido ilegal", malware: "Software malicioso", copyright: "Derechos de autor", spam: "Spam", other: "Otro",
  blockedS: "Bloqueada", storageUnavailable: "El almacenamiento no está disponible.",
  requestFailed: "No se pudo completar la solicitud. Inténtelo de nuevo.",
  resourceNotFound: "No se encontró el recurso solicitado.",
  loginToContinue: "Inicie sesión para continuar.", forbidden: "No tiene permiso para realizar esta acción.",
  invalidCredentials: "Correo o contraseña incorrectos.", invalidMfaCode: "El código de verificación es incorrecto.",
  emailInUse: "El correo ya está registrado.", invalidLink: "El enlace no es válido o ha vencido.",
  registrationClosed: "El registro de usuarios está deshabilitado.", rateLimited: "Demasiados intentos. Inténtelo más tarde.",
  invalidInput: "Revise los datos ingresados.", invalidExpiration: "La duración seleccionada no está permitida.",
  fileUnavailable: "El archivo no está disponible temporalmente.", quotaExceeded: "Supera su cuota de almacenamiento.",
  fileMismatch: "Falta un archivo requerido para reanudar la transferencia.",
  connectionLost: "Se perdió la conexión. Reintente para reanudar.",
  uploadIncomplete: "Aún faltan datos por cargar.", integrityFailed: "La verificación de integridad falló. Vuelva a cargar los archivos.",
  malwareDetected: "Se detectó software malicioso. La transferencia fue bloqueada.",
  uploadClosed: "La transferencia ya no acepta datos.", tooManyFiles: "Supera el número máximo de archivos.",
  smtpUnavailable: "SMTP no está configurado.", invalidWebhookUrl: "Ingrese una URL de webhook válida.",
  lastAdmin: "No se puede eliminar al único administrador.", selfLockout: "No puede quitarse su propio acceso de administrador.",
  exceedsPhysicalQuota: "El límite supera la capacidad física asignada.",

  send: "Enviar", transfers: "Transferencias", account: "Cuenta", admin: "Administración", login: "Iniciar sesión", logout: "Cerrar sesión",
  register: "Crear cuenta", email: "Correo electrónico", password: "Contraseña", forgot: "¿Olvidó su contraseña?", sendLink: "Enviar enlace",
  invitations: "Invitaciones", createInvitation: "Generar enlace de invitación", invitationLink: "Enlace de invitación",
  invitationHelp: "Comparta el enlace para que una persona cree su cuenta. El enlace dura 48 horas y se puede usar una sola vez.",
  acceptInvitation: "Aceptar invitación", invalidInvitation: "La invitación no es válida, ya se utilizó o venció. Solicite un enlace nuevo.",
  copyInvitationFailed: "Seleccione el enlace y cópielo manualmente.",
  invitationQuota: "Cuota de almacenamiento (GB)", quotaEmptyHelp: "Vacío = sin límite de espacio.", accountQuota: "Cuota de la cuenta",
  unlimited: "Sin límite", editQuota: "Cambiar cuota", invalidQuota: "Ingrese una cuota válida en GB (0 o más).",
  newPassword: "Nueva contraseña", save: "Guardar", cancel: "Cancelar", delete: "Eliminar", copy: "Copiar", copied: "Copiado", loading: "Cargando…",
  changePassword: "Cambiar contraseña", currentPassword: "Contraseña actual", confirmPassword: "Confirmar nueva contraseña",
  passwordLength: "Use entre 10 y 256 caracteres.", passwordMismatch: "Las contraseñas nuevas deben coincidir.",
  incorrectCurrentPassword: "La contraseña actual es incorrecta.",
  passwordChanged: "Contraseña actualizada. Se cerraron las demás sesiones.",
  adminChangePasswordHelp: "Al guardar la contraseña nueva se cerrarán todas las sesiones de esta cuenta.",
  adminPasswordChanged: "Contraseña actualizada. Se cerraron todas las sesiones de la cuenta.",
  deleteUser: "Eliminar usuario", deleteUserHelp: "Se eliminarán permanentemente la cuenta y sus transferencias.",
  userDeleted: "Usuario eliminado.",
  dropHere: "Arrastre archivos o carpetas aquí", orChoose: "o elíjalos", chooseFiles: "Elegir archivos", chooseFolder: "Elegir carpeta",
  title: "Título", message: "Mensaje", yourName: "Su nombre", yourEmail: "Su correo", recipientEmail: "Correo del destinatario (opcional)",
  expiresIn: "Vence en", passwordOpt: "Contraseña (opcional)", maxDownloads: "Máximo de descargas (opcional)", notifyDownload: "Avisarme cuando se descargue",
  transfer: "Transferir", files: "archivos", remove: "Quitar", preparing: "Verificando archivos…", uploading: "Subiendo", paused: "En pausa", completing: "Finalizando…",
  pause: "Pausar", resume: "Reanudar", speed: "Velocidad", remaining: "restante", done: "¡Listo! Su transferencia está disponible", link: "Enlace de descarga",
  qr: "Código QR", shareWhatsapp: "WhatsApp", shareTelegram: "Telegram", shareEmail: "Correo", another: "Enviar otra", error: "Error",
  loginRequired: "Inicie sesión para enviar archivos.", pendingUploads: "Cargas interrumpidas", resumeHint: "Seleccione de nuevo los mismos archivos para reanudar",
  download: "Descargar", downloadAll: "Descargar todo (ZIP)", from: "De", expiresAt: "Vence", timeLeft: "Tiempo restante", unlock: "Desbloquear",
  passwordRequired: "Esta transferencia está protegida con contraseña", wrongPassword: "Contraseña incorrecta",
  expired: "Esta transferencia ha vencido", deleted: "Esta transferencia fue eliminada", limitReached: "Se alcanzó el límite de descargas",
  notFound: "Transferencia no encontrada", downloadsLeft: "descargas restantes", total: "Total",
  status: "Estado", created: "Creada", downloads: "Descargas", extend: "Cambiar vencimiento", noTransfers: "Aún no ha enviado nada",
  active: "Activa", uploadingS: "Subiendo", expiredS: "Vencida", deletedS: "Eliminada", cancelledS: "Cancelada", abandonedS: "Abandonada",
  twofa: "Verificación en dos pasos", twofaOn: "Activada", twofaOff: "Desactivada", enable: "Activar", disable: "Desactivar", code: "Código",
  scanQr: "Escanee el código con su app de autenticación e ingrese el código de 6 dígitos.", recoveryCodes: "Códigos de recuperación (guárdelos ahora; no se mostrarán de nuevo)",
  sessions: "Sesiones y dispositivos", revoke: "Revocar", current: "Actual", deleteAccount: "Eliminar mi cuenta", deleteAccountHelp: "Se eliminarán sus transferencias y datos de forma permanente.",
  dashboard: "Panel", users: "Usuarios", settings: "Configuración", audit: "Auditoría", capacity: "Capacidad", used: "Usado", reserved: "Reservado", available: "Disponible",
  runCleanup: "Ejecutar limpieza ahora", worker: "Worker", registration: "Registro de usuarios", open: "Abierto", closed: "Cerrado", guests: "Permitir cargas de invitados",
  maxFile: "Máx. por archivo (GB)", maxTransfer: "Máx. por transferencia (GB)", maxStorage: "Capacidad máxima (GB)", allowedExp: "Duraciones disponibles",
  branding: "Identidad visual", appName: "Nombre", logoUrl: "URL del logotipo", bgUrl: "URL de fondo", primary: "Color principal", accentC: "Color de acento",
  newUser: "Nuevo usuario", role: "Rol", quota: "Cuota (GB)", active2: "Activo", verifyEmail: "Verificando correo…", emailVerified: "Correo verificado",
  resetDone: "Contraseña actualizada. Inicie sesión.", checkMail: "Si el correo existe, recibirá un enlace.", saved: "Guardado", confirm: "¿Confirmar?",
  neverMind: "No tiene cuenta?", haveAccount: "¿Ya tiene cuenta?", unverified: "Su correo aún no está verificado.", resend: "Reenviar verificación",
  daily: "Actividad diaria (subido / liberado)", sources: "Origen", pendingPurge: "Esperando limpieza", platformClosed: "La plataforma no acepta cargas en este momento",
  storageFull: "Sin espacio disponible", tooBig: "Supera el tamaño máximo permitido",
  integrations: "Integraciones", reports: "Denuncias", webhooks: "Webhooks", newWebhook: "Nuevo webhook", url: "URL", events: "Eventos (* = todos)", test: "Probar",
  secretOnce: "Secreto de firma (se muestra una sola vez)", deliveries: "Entregas recientes", channel: "Canal", apiKeys: "API keys", newKey: "Nueva API key", keyOnce: "Copie la clave ahora; no se mostrará de nuevo",
  scopes: "Permisos", rateLimit: "Límite/min", notifications: "Notificaciones", nComplete: "Transferencia lista", nError: "Errores", nDownloaded: "Descargas", nExpiring: "Próxima a vencer", nExpired: "Vencida", nReceived: "Recibidas", nAdmin: "Alertas de administración", devices: "Dispositivos con notificaciones push",
  openInApp: "Abrir en la app", appQrTitle: "QR para configurar la app iOS", appQrHelp: "Escanéelo desde la pantalla de servidor de la app.",
  report: "Denunciar contenido", reportSent: "Denuncia enviada. Gracias.", reason: "Motivo", details: "Detalles", sendReport: "Enviar denuncia", received: "Recibidas", sent: "Enviadas", dismiss: "Descartar", deleteTransfer: "Eliminar transferencia", none: "Sin elementos", configured: "Configurado", notConfigured: "No configurado",
};
const en: typeof es = {
  mainNav: "Main navigation", lightTheme: "Switch to light mode", darkTheme: "Switch to dark mode",
  siteDescription: "Secure file transfer",
  sendHeading: "Send your files with a link",
  sendDescription: "Upload files or folders and share the download link with anyone.",
  maxPerTransfer: "Limit per transfer", deleteWebhook: "Delete webhook",
  deleteTransferHelp: "The download link will no longer be available.",
  requireEmailVerification: "Require email verification", showSender: "Show sender", minAppVersion: "Minimum app version",
  userRole: "User", adminRole: "Administrator", activeSessions: "Active sessions",
  expirationClamped: "The expiry was adjusted to the maximum allowed duration.",
  illegal: "Illegal content", malware: "Malware", copyright: "Copyright", spam: "Spam", other: "Other",
  blockedS: "Blocked", storageUnavailable: "Storage is unavailable.",
  requestFailed: "The request could not be completed. Please try again.",
  resourceNotFound: "The requested resource could not be found.",
  loginToContinue: "Log in to continue.", forbidden: "You do not have permission to perform this action.",
  invalidCredentials: "Incorrect email or password.", invalidMfaCode: "The verification code is incorrect.",
  emailInUse: "This email is already registered.", invalidLink: "The link is invalid or has expired.",
  registrationClosed: "User registration is disabled.", rateLimited: "Too many attempts. Please try again later.",
  invalidInput: "Check the information you entered.", invalidExpiration: "The selected duration is not allowed.",
  fileUnavailable: "The file is temporarily unavailable.", quotaExceeded: "You have exceeded your storage quota.",
  fileMismatch: "A file required to resume the transfer is missing.",
  connectionLost: "Connection lost. Try again to resume.",
  uploadIncomplete: "Some data still needs to be uploaded.", integrityFailed: "The integrity check failed. Upload the files again.",
  malwareDetected: "Malware was detected. The transfer was blocked.",
  uploadClosed: "This transfer no longer accepts data.", tooManyFiles: "The maximum number of files has been exceeded.",
  smtpUnavailable: "SMTP is not configured.", invalidWebhookUrl: "Enter a valid webhook URL.",
  lastAdmin: "The only administrator cannot be deleted.", selfLockout: "You cannot remove your own administrator access.",
  exceedsPhysicalQuota: "The limit exceeds the allocated physical capacity.",

  send: "Send", transfers: "Transfers", account: "Account", admin: "Admin", login: "Log in", logout: "Log out",
  register: "Create account", email: "Email", password: "Password", forgot: "Forgot your password?", sendLink: "Send link",
  invitations: "Invitations", createInvitation: "Generate invitation link", invitationLink: "Invitation link",
  invitationHelp: "Share the link so someone can create their account. The link expires in 48 hours and can be used once.",
  acceptInvitation: "Accept invitation", invalidInvitation: "The invitation is invalid, has already been used, or has expired. Ask for a new link.",
  copyInvitationFailed: "Select the link and copy it manually.",
  invitationQuota: "Storage quota (GB)", quotaEmptyHelp: "Empty = no storage limit.", accountQuota: "Account quota",
  unlimited: "Unlimited", editQuota: "Change quota", invalidQuota: "Enter a valid quota in GB (0 or more).",
  newPassword: "New password", save: "Save", cancel: "Cancel", delete: "Delete", copy: "Copy", copied: "Copied", loading: "Loading…",
  changePassword: "Change password", currentPassword: "Current password", confirmPassword: "Confirm new password",
  passwordLength: "Use between 10 and 256 characters.", passwordMismatch: "The new passwords must match.",
  incorrectCurrentPassword: "The current password is incorrect.",
  passwordChanged: "Password updated. Your other sessions were signed out.",
  adminChangePasswordHelp: "Saving the new password will sign this account out of all sessions.",
  adminPasswordChanged: "Password updated. All sessions for this account were signed out.",
  deleteUser: "Delete user", deleteUserHelp: "This will permanently delete the account and its transfers.",
  userDeleted: "User deleted.",
  dropHere: "Drag files or folders here", orChoose: "or choose them", chooseFiles: "Choose files", chooseFolder: "Choose folder",
  title: "Title", message: "Message", yourName: "Your name", yourEmail: "Your email", recipientEmail: "Recipient email (optional)",
  expiresIn: "Expires in", passwordOpt: "Password (optional)", maxDownloads: "Max downloads (optional)", notifyDownload: "Notify me when downloaded",
  transfer: "Transfer", files: "files", remove: "Remove", preparing: "Verifying files…", uploading: "Uploading", paused: "Paused", completing: "Finishing…",
  pause: "Pause", resume: "Resume", speed: "Speed", remaining: "left", done: "Done! Your transfer is available", link: "Download link",
  qr: "QR code", shareWhatsapp: "WhatsApp", shareTelegram: "Telegram", shareEmail: "Email", another: "Send another", error: "Error",
  loginRequired: "Log in to send files.", pendingUploads: "Interrupted uploads", resumeHint: "Select the same files again to resume",
  download: "Download", downloadAll: "Download all (ZIP)", from: "From", expiresAt: "Expires", timeLeft: "Time left", unlock: "Unlock",
  passwordRequired: "This transfer is password protected", wrongPassword: "Wrong password",
  expired: "This transfer has expired", deleted: "This transfer was deleted", limitReached: "Download limit reached",
  notFound: "Transfer not found", downloadsLeft: "downloads left", total: "Total",
  status: "Status", created: "Created", downloads: "Downloads", extend: "Change expiry", noTransfers: "You haven't sent anything yet",
  active: "Active", uploadingS: "Uploading", expiredS: "Expired", deletedS: "Deleted", cancelledS: "Cancelled", abandonedS: "Abandoned",
  twofa: "Two-step verification", twofaOn: "Enabled", twofaOff: "Disabled", enable: "Enable", disable: "Disable", code: "Code",
  scanQr: "Scan the code with your authenticator app and enter the 6-digit code.", recoveryCodes: "Recovery codes (save them now; they won't be shown again)",
  sessions: "Sessions and devices", revoke: "Revoke", current: "Current", deleteAccount: "Delete my account", deleteAccountHelp: "Your transfers and data will be permanently deleted.",
  dashboard: "Dashboard", users: "Users", settings: "Settings", audit: "Audit", capacity: "Capacity", used: "Used", reserved: "Reserved", available: "Available",
  runCleanup: "Run cleanup now", worker: "Worker", registration: "User registration", open: "Open", closed: "Closed", guests: "Allow guest uploads",
  maxFile: "Max per file (GB)", maxTransfer: "Max per transfer (GB)", maxStorage: "Max capacity (GB)", allowedExp: "Available durations",
  branding: "Branding", appName: "Name", logoUrl: "Logo URL", bgUrl: "Background URL", primary: "Primary color", accentC: "Accent color",
  newUser: "New user", role: "Role", quota: "Quota (GB)", active2: "Active", verifyEmail: "Verifying email…", emailVerified: "Email verified",
  resetDone: "Password updated. Log in.", checkMail: "If the email exists, you'll receive a link.", saved: "Saved", confirm: "Confirm?",
  neverMind: "No account?", haveAccount: "Already have an account?", unverified: "Your email is not verified yet.", resend: "Resend verification",
  daily: "Daily activity (uploaded / freed)", sources: "Source", pendingPurge: "Waiting for cleanup", platformClosed: "The platform is not accepting uploads right now",
  storageFull: "No space available", tooBig: "Exceeds the maximum allowed size",
  integrations: "Integrations", reports: "Reports", webhooks: "Webhooks", newWebhook: "New webhook", url: "URL", events: "Events (* = all)", test: "Test",
  secretOnce: "Signing secret (shown once)", deliveries: "Recent deliveries", channel: "Channel", apiKeys: "API keys", newKey: "New API key", keyOnce: "Copy the key now; it won't be shown again",
  scopes: "Scopes", rateLimit: "Limit/min", notifications: "Notifications", nComplete: "Transfer ready", nError: "Errors", nDownloaded: "Downloads", nExpiring: "Expiring soon", nExpired: "Expired", nReceived: "Received", nAdmin: "Admin alerts", devices: "Push notification devices",
  openInApp: "Open in app", appQrTitle: "QR to set up the iOS app", appQrHelp: "Scan it from the app's server screen.",
  report: "Report content", reportSent: "Report sent. Thank you.", reason: "Reason", details: "Details", sendReport: "Send report", received: "Received", sent: "Sent", dismiss: "Dismiss", deleteTransfer: "Delete transfer", none: "Nothing here", configured: "Configured", notConfigured: "Not configured",
};
export const dict: Record<Lang, typeof es> = { es, en };
export type Key = keyof typeof es;

const errorKeys: Partial<Record<string, Key>> = {
  invalid_password: "wrongPassword",
  transfer_expired: "expired",
  transfer_deleted: "deleted",
  download_limit_reached: "limitReached",
  password_required: "passwordRequired",
  insufficient_storage: "storageFull",
  storage_unavailable: "storageUnavailable",
  file_unavailable: "fileUnavailable",
  file_too_large: "tooBig",
  transfer_too_large: "tooBig",
  user_quota_exceeded: "quotaExceeded",
  too_many_files: "tooManyFiles",
  invalid_credentials: "invalidCredentials",
  incorrect_current_password: "incorrectCurrentPassword",
  invalid_mfa_code: "invalidMfaCode",
  email_in_use: "emailInUse",
  email_not_verified: "unverified",
  registration_closed: "registrationClosed",
  invalid_invitation: "invalidInvitation",
  invalid_token: "invalidLink",
  unauthorized: "loginToContinue",
  session_revoked: "loginToContinue",
  forbidden: "forbidden",
  rate_limited: "rateLimited",
  validation_error: "invalidInput",
  invalid_path: "invalidInput",
  invalid_events: "invalidInput",
  invalid_scopes: "invalidInput",
  invalid_expiration: "invalidExpiration",
  expiration_exceeds_limit: "invalidExpiration",
  upload_incomplete: "uploadIncomplete",
  integrity_failed: "integrityFailed",
  malware_detected: "malwareDetected",
  transfer_not_uploading: "uploadClosed",
  file_mismatch: "fileMismatch",
  network: "connectionLost",
  smtp_not_configured: "smtpUnavailable",
  invalid_webhook_url: "invalidWebhookUrl",
  last_admin: "lastAdmin",
  self_lockout: "selfLockout",
  exceeds_physical_quota: "exceedsPhysicalQuota",
};

export function errorKey(error: unknown, notFound: Key = "resourceNotFound"): Key {
  const code = (error as { code?: unknown } | null)?.code;
  if (code === "not_found") return notFound;
  if (typeof code === "string" && Object.hasOwn(errorKeys, code)) return errorKeys[code] ?? "requestFailed";
  return "requestFailed";
}

const transferStatusKeys: Partial<Record<string, Key>> = {
  active: "active",
  uploading: "uploadingS",
  expired: "expiredS",
  deleted: "deletedS",
  cancelled: "cancelledS",
  abandoned: "abandonedS",
  blocked: "blockedS",
};

export function transferStatusKey(status: string): Key | undefined {
  return Object.hasOwn(transferStatusKeys, status) ? transferStatusKeys[status] : undefined;
}

export const reportReasons = ["illegal", "malware", "copyright", "spam", "other"] as const;
