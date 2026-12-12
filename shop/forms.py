from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError
from .models import Product, StaffEnquiry, Order, Payment


class StaffAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise ValidationError('This area is for Flower Hut staff.', code='not_staff')


class StaffAccountForm(UserCreationForm):
    role = forms.ChoiceField(choices=[('staff', 'Staff'), ('manager', 'Manager')])

    class Meta:
        model = get_user_model()
        fields = ['username', 'first_name', 'last_name', 'email']

    def __init__(self, *args, can_create_manager=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not can_create_manager:
            # Never accept privilege fields from a manager's POST data.
            self.fields.pop('role')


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
        help_text='We’ll call you to confirm availability for your chosen date.',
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
        help_text='A town or area is enough. We’ll confirm delivery options and any charge when we call.',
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



class StaffEnquiryForm(forms.ModelForm):
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    class Meta:
        model = StaffEnquiry
        fields = ['customer_name', 'customer_phone', 'product', 'quantity', 'preferred_date', 'fulfilment', 'delivery_area', 'card_message', 'request_details', 'quoted_total', 'status']
        labels = {'customer_name': 'Customer name', 'customer_phone': 'Customer phone number', 'product': 'Flower arrangement', 'quoted_total': 'Quoted total (EC$)', 'request_details': 'Customer request / custom arrangement'}
        help_texts = {'customer_phone': 'Optional. Use the customer’s international number, including + and country code. Seven-digit numbers use Saint Lucia (+1 758).', 'product': 'Optional for custom arrangements. Listed availability does not reserve flowers.', 'preferred_date': 'Leave blank if the customer has not chosen a date. Past dates are allowed for backfilling enquiries.', 'quoted_total': 'Optional. Record the total quoted in the conversation; payment is handled separately.', 'card_message': 'Optional · up to 500 characters.'}
        widgets = {'preferred_date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}), 'card_message': forms.Textarea(attrs={'rows': 3}), 'request_details': forms.Textarea(attrs={'rows': 4}), 'quantity': forms.NumberInput(attrs={'min': 1, 'max': 99}), 'quoted_total': forms.NumberInput(attrs={'min': 0, 'step': '0.01'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['revision'].initial = self.instance.revision if self.instance.pk else 1
        self.fields['product'].empty_label = 'Custom arrangement / no catalogue flower'
        self.fields['customer_phone'].required = False
        self.fields['quantity'].max_value = 99
        self.fields['fulfilment'].widget.attrs['x-model'] = 'fulfilment'
        self.fields['delivery_area'].widget.attrs.update({':disabled': "fulfilment !== 'delivery'", ':required': "fulfilment === 'delivery'"})

    def clean_customer_phone(self):
        value = self.cleaned_data['customer_phone'].strip()
        if not value:
            return ''
        if any(character not in '+0123456789 ()-' for character in value) or ('+' in value and not value.startswith('+')) or value.count('+') > 1:
            raise ValidationError('Enter a valid phone number using digits and an optional leading +.')
        digits = ''.join(character for character in value if character.isdigit())
        if not value.startswith('+') and len(digits) == 7:
            digits = '1758' + digits
        elif not value.startswith('+') and len(digits) == 10 and digits.startswith('758'):
            digits = '1' + digits
        if not 8 <= len(digits) <= 15 or digits.startswith('0'):
            raise ValidationError('Use an international number, or a seven-digit Saint Lucia number.')
        return '+' + digits

    def clean_quantity(self):
        value = self.cleaned_data['quantity']
        if not 1 <= value <= 99:
            raise ValidationError('Choose a quantity between 1 and 99.')
        return value

    def clean(self):
        data = super().clean()
        if data.get('fulfilment') == 'delivery' and not data.get('delivery_area'):
            self.add_error('delivery_area', 'Enter the delivery town or area.')
        if data.get('fulfilment') == 'collection':
            data['delivery_area'] = ''
        if not data.get('product') and not data.get('request_details') and not self.instance.product_name:
            self.add_error('request_details', 'Describe the custom arrangement or customer request.')
        return data


class StaffEnquiryStatusForm(forms.Form):
    status = forms.ChoiceField(choices=StaffEnquiry.Status.choices, label='Enquiry status')
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)


class StaffEnquiryNoteForm(forms.Form):
    body = forms.CharField(max_length=2000, label='Add a staff note', widget=forms.Textarea(attrs={'rows': 3, 'placeholder': 'A follow-up, customer preference, or preparation update…'}))


class CustomerEnquiryForm(EnquiryForm):
    customer_name = forms.CharField(max_length=120, label='Your name', widget=forms.TextInput(attrs={'autocomplete': 'name'}))
    customer_phone = forms.CharField(max_length=30, label='Phone number', widget=forms.TextInput(attrs={'type': 'tel', 'autocomplete': 'tel'}), help_text='Flower Hut will call you to confirm your request.')
    quantity = forms.IntegerField(min_value=1, max_value=99, initial=1)
    request_details = forms.CharField(required=False, max_length=2000, label='Anything else we should know?', widget=forms.Textarea(attrs={'rows': 3}))
    submission_key = forms.UUIDField(widget=forms.HiddenInput)
    website = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(['customer_name', 'customer_phone', 'quantity', 'preferred_date', 'fulfilment', 'delivery_area', 'card_message', 'request_details', 'submission_key', 'website'])

    def clean_customer_phone(self):
        return StaffEnquiryForm.clean_customer_phone(self)

    def clean_website(self):
        if self.cleaned_data['website']:
            raise ValidationError('Please leave this field empty.')
        return ''


class OrderConfirmationForm(forms.Form):
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    preferred_date = forms.DateField(label='Agreed collection / delivery date', widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    fulfilment = forms.ChoiceField(choices=StaffEnquiry.Fulfilment.choices, widget=forms.Select(attrs={'x-model': 'fulfilment'}))
    delivery_address = forms.CharField(required=False, max_length=1000, widget=forms.Textarea(attrs={'rows': 3}), help_text='Full delivery address and directions, confirmed with the customer.')
    flowers_subtotal = forms.DecimalField(
        max_digits=9, decimal_places=2, min_value=0, label='Flowers subtotal (EC$)',
        help_text='Enter the agreed price for all flowers in this order, before delivery.',
        widget=forms.NumberInput(attrs={'x-model': 'subtotal'}),
    )
    delivery_fee = forms.DecimalField(
        required=False, max_digits=9, decimal_places=2, min_value=0, label='Delivery fee (EC$)',
        help_text='Enter the agreed fee for this address. Use 0 for free delivery.',
        widget=forms.NumberInput(attrs={
            'x-model': 'fee', ':disabled': "fulfilment !== 'delivery'", ':required': "fulfilment === 'delivery'",
        }),
    )
    availability_confirmed = forms.BooleanField(label='I have confirmed availability, contact details and the agreed price with the customer.')

    def clean(self):
        data = super().clean()
        fulfilment = data.get('fulfilment')
        if fulfilment == StaffEnquiry.Fulfilment.DELIVERY:
            if not data.get('delivery_address'):
                self.add_error('delivery_address', 'Confirm the full delivery address.')
            if 'delivery_fee' in data and data['delivery_fee'] is None:
                self.add_error('delivery_fee', 'Enter a delivery fee or 0 for free delivery.')
        elif fulfilment == StaffEnquiry.Fulfilment.COLLECTION:
            data['delivery_address'] = ''
            data['delivery_fee'] = None

        subtotal = data.get('flowers_subtotal')
        if subtotal is not None:
            total = subtotal + (data.get('delivery_fee') or Decimal('0.00'))
            if total > Decimal('9999999.99'):
                self.add_error(None, 'The total including delivery must be EC$9,999,999.99 or less.')
            else:
                data['agreed_total'] = total
        return data


class OrderStatusForm(forms.Form):
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    status = forms.ChoiceField(choices=Order.Status.choices, label='Order status')
    reason = forms.CharField(required=False, max_length=1000, label='Reason / preparation note', widget=forms.Textarea(attrs={'rows': 3}))

    def clean(self):
        data = super().clean()
        if data.get('status') == 'cancelled' and not data.get('reason'):
            self.add_error('reason', 'Record the reason for cancellation.')
        return data


class PaymentForm(forms.ModelForm):
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    submission_key = forms.UUIDField(widget=forms.HiddenInput)

    class Meta:
        model = Payment
        fields = ['amount', 'method', 'received_on', 'reference', 'note']
        labels = {'amount': 'Amount received (EC$)', 'reference': 'Receipt / bank reference', 'received_on': 'Date received'}
        widgets = {'received_on': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}), 'note': forms.Textarea(attrs={'rows': 2})}

    def clean_received_on(self):
        from django.utils import timezone
        value = self.cleaned_data['received_on']
        if value > timezone.localdate():
            raise ValidationError('Only record payments already received.')
        return value


class PaymentVoidForm(forms.Form):
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    reason = forms.CharField(max_length=500, label='Reason for correcting this payment recording', widget=forms.Textarea(attrs={'rows': 3}))
