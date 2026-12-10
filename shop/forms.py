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


class EnquiryForm(forms.Form):
    preferred_date = forms.DateField(
        label='Preferred date',
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        help_text='We’ll confirm availability for your chosen date on WhatsApp.',
    )
    fulfilment = forms.ChoiceField(
        label='How would you like to receive your flowers?',
        choices=[('collection', 'Collection'), ('delivery', 'Delivery')],
        initial='collection',
        widget=forms.RadioSelect(attrs={'x-model': 'fulfilment'}),
    )
    delivery_area = forms.CharField(
        label='Delivery town or area', required=False, max_length=120,
        widget=forms.TextInput(attrs={'placeholder': 'For example, Castries', ':required': "fulfilment === 'delivery'", ':disabled': "fulfilment !== 'delivery'"}),
        help_text='A town or area is enough. We’ll confirm delivery options and any charge in the chat.',
    )
    card_message = forms.CharField(
        label='Card message', required=False, max_length=500,
        widget=forms.Textarea(attrs={'rows': 4, 'placeholder': 'A little something from the heart…'}),
        help_text='Optional · up to 500 characters.',
    )

    def __init__(self, *args, **kwargs):
        from django.utils import timezone
        super().__init__(*args, **kwargs)
        self.fields['preferred_date'].widget.attrs['min'] = timezone.localdate().isoformat()

    def clean_preferred_date(self):
        from django.utils import timezone
        value = self.cleaned_data['preferred_date']
        if value < timezone.localdate():
            raise ValidationError('Choose today or a future date.')
        return value

    def clean(self):
        data = super().clean()
        if data.get('fulfilment') == 'delivery' and not data.get('delivery_area'):
            self.add_error('delivery_area', 'Enter the town or area for your delivery enquiry.')
        if data.get('fulfilment') == 'collection':
            data['delivery_area'] = ''
        return data

    def message_for(self, product):
        if not self.is_valid():
            raise ValueError('Validate the enquiry before building a message.')
        data = self.cleaned_data
        lines = [
            'Hi Flower Hunt! I’d like to enquire about:', '',
            f'Item: {product.code}', f'Arrangement: {product.name}',
            f'Listed price: EC${product.price:.2f}',
            f'Preferred date: {data["preferred_date"].strftime("%A, %d %B %Y")}',
            f'Receiving flowers: {dict(self.fields["fulfilment"].choices)[data["fulfilment"]]}',
        ]
        if data['fulfilment'] == 'delivery':
            lines.append(f'Delivery area: {data["delivery_area"]}')
        if data.get('card_message'):
            lines.extend(['', 'Card message:', data['card_message']])
        lines.extend(['', 'Please confirm availability, the final price and collection or delivery arrangements for my preferred date.'])
        return '\n'.join(lines)
