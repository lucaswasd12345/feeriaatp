import qrcode
import io
import base64

def generar_codigo_qr_base64(contenido):
    """
    Genera un código QR a partir de un contenido (texto o URL).
    Devuelve la imagen del QR codificada en Base64.
    """
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,  # Mayor corrección de errores para mejor escaneo
        box_size=10,
        border=4,
    )
    qr.add_data(contenido)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")
    
    # Guardar la imagen en memoria
    buffered = io.BytesIO()
    img.save(buffered, format="PNG")
    
    # Codificar la imagen a Base64
    img_str = base64.b64encode(buffered.getvalue()).decode("utf-8")
    return img_str
