from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from PIL import Image, PngImagePlugin

from .forms import ProductForm
from .uploads import ProductImageField


def photo():
    stream = BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Comment", "Private note")
    Image.new("RGBA", (80, 60)).save(stream, "PNG", pnginfo=metadata)
    return SimpleUploadedFile("original.png", stream.getvalue(), "image/png")


class ProductUploadTests(SimpleTestCase):
    def test_uploaded_photo_normalized_without_original_metadata(self):
        saved = ProductImageField().clean(photo())
        self.assertRegex(saved.name, r"^[a-f0-9]{32}\.webp$")
        with Image.open(saved) as result:
            self.assertEqual(result.format, "WEBP")
            self.assertEqual(result.size, (80, 60))
            self.assertNotIn("Comment", result.info)

    def test_reject_non_image(self):
        with self.assertRaises(ValidationError):
            ProductImageField().clean(SimpleUploadedFile("sample.png", b"not an image"))

    def test_upload_limits(self):
        with override_settings(PRODUCT_IMAGE_MAX_PIXELS=4000), self.assertRaises(ValidationError):
            ProductImageField().clean(photo())
        with override_settings(PRODUCT_IMAGE_MAX_BYTES=20), self.assertRaises(ValidationError):
            ProductImageField().clean(photo())

    def test_editor_preserves_formatting_without_importing_custom_attributes(self):
        field = ProductForm.base_fields["product_details"]
        value = field.widget.format_value('<p class="old-format">Great <b>sound</b></p>')
        self.assertEqual(value, "<p>Great <b>sound</b></p>")
