import requests

from urllib.parse import urlencode
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def generar_enlace_recuperacion(usuario):
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    token = default_token_generator.make_token(usuario)

    parametros = urlencode({
        "uid": uid,
        "token": token,
    })

    return f"{settings.PASSWORD_RESET_URL}?{parametros}"


def enviar_correo_recuperacion(usuario):
    if not settings.RESEND_API_KEY:
        raise RuntimeError(
            "El servicio de correo no está configurado."
        )


    enlace = generar_enlace_recuperacion(usuario)

    contenido = f"""
    <div style="background:#e8f5ec;
                padding:30px 15px;
                font-family:Arial,sans-serif;">

        <div style="max-width:500px;
                    margin:auto;
                    background:#ffffff;
                    border-radius:20px;
                    padding:30px;
                    border:1px solid #d9e2dc;
                    color:#333333;">

            <div style="text-align:center;
                        margin-bottom:30px;">

                <div style="width:65px;
                            height:65px;
                            line-height:65px;
                            background:#198754;
                            color:#ffffff;
                            border-radius:18px;
                            margin:0 auto 18px;
                            font-size:32px;
                            font-weight:bold;">
                    P
                </div>

                <h1 style="color:#198754;
                           font-size:27px;
                           margin:0 0 8px;">
                    PowerFit Copiapó
                </h1>

                <p style="color:#777777;
                          font-size:15px;
                          margin:0;">
                    Recuperación de contraseña
                </p>

            </div>

            <h2 style="color:#26352c;
                       font-size:21px;">
                Restablece tu contraseña
            </h2>

            <p style="font-size:15px;line-height:1.6;">
                Hemos recibido una solicitud para
                restablecer tu contraseña.
            </p>

            <p style="font-size:15px;line-height:1.6;">
                Presiona el siguiente botón para
                crear una nueva contraseña.
            </p>

            <div style="margin:30px 0;text-align:center;">

                <a href="{enlace}"
                   style="display:inline-block;
                          background:#198754;
                          color:#ffffff;
                          padding:15px 24px;
                          border-radius:10px;
                          text-decoration:none;
                          font-size:15px;
                          font-weight:bold;">
                    Restablecer contraseña
                </a>

            </div>

            <div style="background:#e8f5ec;
                        border-radius:10px;
                        padding:16px;
                        color:#146c43;
                        font-size:14px;
                        line-height:1.6;">

                Este enlace tiene una vigencia de
                <strong>30 minutos</strong> y solo puede
                utilizarse una vez.

            </div>

            <p style="font-size:14px;
                      line-height:1.6;
                      margin-top:22px;">

                Si no solicitaste este cambio,
                puedes ignorar este correo.

            </p>

            <hr style="border:none;
                       border-top:1px solid #d9e2dc;
                       margin:25px 0;">

            <p style="color:#777777;
                      font-size:12px;
                      text-align:center;
                      line-height:1.6;">

                PowerFit Copiapó<br>
                Este correo fue generado automáticamente.

            </p>

        </div>

    </div>
    """

    respuesta = requests.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {settings.RESEND_API_KEY.strip()}",
            "Content-Type": "application/json",
        },
        json={
            "from": settings.RESEND_FROM_EMAIL,
            "to": [usuario.email],
            "subject": "Recuperación de contraseña - PowerFit Copiapó",
            "html": contenido,
        },
        timeout=30,
    )

    respuesta.raise_for_status()

    return respuesta.json()
