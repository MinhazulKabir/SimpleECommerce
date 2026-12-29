from io import BytesIO
from uuid import uuid4

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps


class ProductImageField(forms.FileField):
    """Only store a fresh, metadata-free raster image under a generated name."""

    def to_python(self, data):
        upload = super().to_python(data)
        if upload is None:
            return None
        if upload.size > settings.PRODUCT_IMAGE_MAX_BYTES:
            raise ValidationError("Choose an image smaller than 5 MB.")

        try:
            with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as source:
                if source.width * source.height > settings.PRODUCT_IMAGE_MAX_PIXELS:
                    raise ValidationError("Choose an image no larger than 16 megapixels.")
                if getattr(source, "is_animated", False):
                    raise ValidationError("Choose a still image.")
                ImageOps.exif_transpose(source, in_place=True)
                source.thumbnail((2560, 2560))
                image = source.convert("RGBA" if source.has_transparency_data else "RGB")
                image.info.clear()
                output = BytesIO()
                image.save(output, format="WEBP", quality=90)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValidationError("Choose a valid JPEG, PNG or WebP image.") from exc

        return SimpleUploadedFile(f"{uuid4().hex}.webp", output.getvalue(), "image/webp")
