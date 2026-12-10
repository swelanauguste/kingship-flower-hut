from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from .models import Product


class StaffAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise ValidationError('This area is for Flower Hunt staff.', code='not_staff')


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['name', 'description', 'price', 'occasion', 'image', 'label', 'available', 'featured', 'display_order']
        labels = {'price': 'Price (EC$)', 'image': 'Flower photo', 'label': 'Short badge', 'available': 'Available for enquiries', 'featured': 'Feature on the homepage', 'display_order': 'Display order'}
        help_texts = {'label': 'Optional, for example: Birthday favourite.', 'display_order': 'Lower numbers appear first.', 'image': 'Upload a JPG, PNG, or WebP image, up to 10 MB.', 'featured': 'The first featured, available flower appears in the homepage hero.'}
        widgets = {'description': forms.Textarea(attrs={'rows': 5}), 'price': forms.NumberInput(attrs={'min': '0', 'step': '0.01'}), 'image': forms.ClearableFileInput(attrs={'accept': 'image/jpeg,image/png,image/webp', '@change': "preview = $event.target.files[0] ? URL.createObjectURL($event.target.files[0]) : ''"})}

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image and hasattr(image, 'content_type'):
            if image.size > 10 * 1024 * 1024:
                raise ValidationError('Choose a photo smaller than 10 MB.')
            if image.image.format not in {'JPEG', 'PNG', 'WEBP'}:
                raise ValidationError('Choose a JPG, PNG, or WebP photo.')
        return image
