import Link from "next/link";

export const metadata = { title: "Soporte | We Pipa" };

export default function SupportPage() {
  return (
    <article lang="es" className="surface space-y-5">
      <h1 className="page-title">Soporte de We Pipa</h1>
      <section>
        <h2 className="text-xl font-semibold">Contacto</h2>
        <p>Para soporte, consultas de privacidad o denuncias, escribe a <a className="underline" href="mailto:seba.danker@icloud.com">seba.danker@icloud.com</a>.
          No envíes contraseñas ni archivos sensibles.</p>
      </section>
      <section>
        <h2 className="text-xl font-semibold">¿Necesitas ayuda con la app?</h2>
        <p>Escribe a <a className="underline" href="mailto:seba.danker@icloud.com">seba.danker@icloud.com</a> para recibir ayuda por correo.</p>
        <p>Describe qué intentabas hacer, qué mensaje apareció y qué versión de la app o del navegador usas.
          Las incidencias son públicas. Omite datos personales, contraseñas, archivos y enlaces de descarga.</p>
        <a className="underline" href="https://github.com/SDanker/wepipa/issues/new">Abrir una consulta técnica en GitHub</a>
      </section>
      <section>
        <h2 className="text-xl font-semibold">Acceso a tu cuenta</h2>
        <p>Si olvidaste tu contraseña, puedes <Link className="underline" href="/forgot">solicitar un enlace de recuperación</Link>.
          Si el enlace a una transferencia venció, pide a quien la envió que cree una nueva.</p>
      </section>
      <section>
        <h2 className="text-xl font-semibold">Denunciar una transferencia</h2>
        <p>Abre su página de descarga y selecciona «Denunciar contenido» para enviar el aviso al administrador.</p>
      </section>
      <Link className="underline" href="/privacy">Política de privacidad</Link>
    </article>
  );
}
