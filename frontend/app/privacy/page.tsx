import Link from "next/link";

export const metadata = { title: "Política de privacidad | We Pipa" };

export default function PrivacyPage() {
  return (
    <article lang="es" className="surface space-y-5">
      <h1 className="page-title">Política de privacidad de We Pipa</h1>
      <p className="muted">Actualizada el 6 de diciembre de 2026</p>
      <section>
        <h2 className="text-xl font-semibold">Cuenta y seguridad</h2>
        <p>We Pipa utiliza tu correo, nombre opcional y una huella criptográfica de tu contraseña para gestionar tu cuenta.
          Registra sesiones, actividad de seguridad y direcciones IP para proteger el servicio y limitar los abusos.</p>
      </section>
      <section>
        <h2 className="text-xl font-semibold">Archivos y destinatarios</h2>
        <p>Para entregar una transferencia, el servicio procesa los archivos que eliges, sus nombres, el título, el mensaje
          y los correos de envío que indiques. Quien tenga el enlace puede descargar los archivos mientras esté activo,
          con la contraseña si configuraste una. Al vencer o eliminarse la transferencia se inicia la limpieza de sus archivos.
          Los registros operativos y las copias de seguridad de la base de datos siguen sus propios ciclos de conservación.</p>
      </section>
      <section>
        <h2 className="text-xl font-semibold">Notificaciones y proveedores</h2>
        <p>Si activas las notificaciones, el servicio registra el dispositivo y su token para enviar avisos mediante Apple.
          El proveedor de correo procesa las direcciones y los mensajes enviados por el servicio. Cloudflare gestiona la conexión
          pública. Las integraciones habilitadas por el administrador pueden recibir eventos de transferencias.
          We Pipa no vende datos ni utiliza seguimiento publicitario.</p>
      </section>
      <section>
        <h2 className="text-xl font-semibold">Control de tus datos</h2>
        <p>Puedes gestionar tus sesiones y eliminar tus transferencias. Para borrar tu cuenta y tus transferencias,
          abre «Perfil» en la app o «Cuenta» en la web y selecciona «Eliminar mi cuenta».</p>
        <p>Para consultas de privacidad o solicitudes sobre tus datos personales, escribe a <a className="underline" href="mailto:seba.danker@icloud.com">seba.danker@icloud.com</a>.</p>
        <Link className="underline" href="/support">Ayuda y contacto de We Pipa</Link>
      </section>
    </article>
  );
}
