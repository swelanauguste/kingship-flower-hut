from uuid import uuid4
from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import F
from django.templatetags.static import static

class StoreSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    workflows_enabled = models.BooleanField(default=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='single_store_settings')]


class ProductCodeSequence(models.Model):
    """Keep allocated item numbers even after a product is deleted."""

    last_number = models.PositiveBigIntegerField(default=0)


class Product(models.Model):
    class Occasion(models.TextChoices):
        EVERYDAY = 'everyday', 'Just because'
        BIRTHDAY = 'birthday', 'Birthdays'
        LOVE = 'love', 'Love & romance'
        CELEBRATION = 'celebration', 'Celebrations'

    code = models.CharField(max_length=24, unique=True, editable=False, help_text='Automatically assigned item number.')
    name = models.CharField(max_length=120)
    description = models.TextField()
    price = models.DecimalField(max_digits=9, decimal_places=2, validators=[MinValueValidator(0)])
    occasion = models.CharField(max_length=20, choices=Occasion.choices)
    image = models.ImageField(upload_to='products/', blank=True)
    reference_image = models.CharField(max_length=100, blank=True, help_text='Optional bundled image path relative to static/.')
    image_style = models.CharField(max_length=20, blank=True, editable=False)
    label = models.CharField(max_length=40, blank=True)
    available = models.BooleanField(default=True)
    featured = models.BooleanField(default=False)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['display_order', 'id']

    def __str__(self):
        return f'{self.code} · {self.name}'

    def save(self, *args, **kwargs):
        using = kwargs.get('using') or self._state.db or 'default'
        if self.code:
            if self._state.adding and self.code.startswith('FH-') and self.code[3:].isdigit():
                # Reserve explicitly supplied reference codes as well.
                with transaction.atomic(using=using):
                    ProductCodeSequence.objects.using(using).filter(pk=1).update(
                        last_number=models.Case(
                            models.When(last_number__lt=int(self.code[3:]), then=models.Value(int(self.code[3:]))),
                            default=F('last_number'),
                            output_field=models.PositiveBigIntegerField(),
                        )
                    )
                    return super().save(*args, **kwargs)
            return super().save(*args, **kwargs)
        with transaction.atomic(using=using):
            while True:
                # Acquire the write lock before reading the allocated number.
                ProductCodeSequence.objects.using(using).filter(pk=1).update(last_number=F('last_number') + 1)
                sequence = ProductCodeSequence.objects.using(using).get(pk=1)
                self.code = f'FH-{sequence.last_number:03d}'
                if not Product.objects.using(using).filter(code=self.code).exists():
                    break
            return super().save(*args, **kwargs)

    @property
    def image_url(self):
        return self.image.url if self.image else static(self.reference_image) if self.reference_image else ''

    @property
    def photo_style(self):
        return '' if self.image else self.image_style

    @property
    def enquiry_url(self):
        from django.urls import reverse
        return reverse('shop:enquiry', args=[self.code])


class UsageDaily(models.Model):
    day = models.DateField(db_index=True)
    event = models.CharField(max_length=30)
    product_code = models.CharField(max_length=24, blank=True)
    source = models.CharField(max_length=24)
    device = models.CharField(max_length=12)
    count = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'event', 'product_code', 'source', 'device'], name='unique_daily_usage')]


class RequestDaily(models.Model):
    day = models.DateField(db_index=True)
    route = models.CharField(max_length=100)
    status_code = models.PositiveSmallIntegerField()
    count = models.PositiveBigIntegerField(default=0)
    total_ms = models.FloatField(default=0)
    max_ms = models.FloatField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'route', 'status_code'], name='unique_daily_request')]


class MonitorCheck(models.Model):
    checked_at = models.DateTimeField(db_index=True)
    healthy = models.BooleanField()
    duration_ms = models.PositiveIntegerField()
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    detail = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ['-checked_at']


class LocationDaily(models.Model):
    day = models.DateField(db_index=True)
    country_code = models.CharField(max_length=2, blank=True)
    country_name = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=150, blank=True)
    status = models.CharField(max_length=20, default='unknown')
    count = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['day', 'country_code', 'country_name', 'city', 'status'], name='unique_daily_location')]


class StaffEnquiry(models.Model):
    class Status(models.TextChoices):
        NEW = 'new', 'New'
        CONFIRMED = 'confirmed', 'Confirmed'
        READY = 'ready', 'Ready'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    class Fulfilment(models.TextChoices):
        COLLECTION = 'collection', 'Collection'
        DELIVERY = 'delivery', 'Delivery'

    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=20, blank=True)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name='staff_enquiries')
    product_code = models.CharField(max_length=24, blank=True, editable=False)
    product_name = models.CharField(max_length=120, editable=False)
    quantity = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    preferred_date = models.DateField(null=True, blank=True, db_index=True)
    fulfilment = models.CharField(max_length=12, choices=Fulfilment.choices, default=Fulfilment.COLLECTION)
    delivery_area = models.CharField(max_length=120, blank=True)
    card_message = models.TextField(blank=True, max_length=500)
    request_details = models.TextField(blank=True, max_length=2000)
    quoted_total = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW, db_index=True)
    revision = models.PositiveIntegerField(default=1, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='recorded_flower_enquiries')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='updated_flower_enquiries')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    demo_key = models.CharField(max_length=40, unique=True, null=True, blank=True, editable=False)
    submission_key = models.UUIDField(unique=True, null=True, blank=True, editable=False)
    source = models.CharField(max_length=12, choices=[('staff', 'Staff'), ('website', 'Website')], default='staff', editable=False)

    class Meta:
        ordering = ['-updated_at', '-pk']
        verbose_name_plural = 'staff enquiries'
        permissions = [('manage_staff', 'Can add staff and review staff progress')]

    @property
    def reference(self):
        return f'ENQ-{self.pk:05d}' if self.pk else 'New enquiry'

    @property
    def is_open(self):
        return self.status not in {self.Status.COMPLETED, self.Status.CANCELLED}

    @property
    def is_overdue(self):
        from django.utils import timezone
        return self.is_open and self.preferred_date is not None and self.preferred_date < timezone.localdate()

    @property
    def customer_call_url(self):
        if not self.customer_phone:
            return ''
        digits = self.customer_phone.lstrip('+')
        if not digits.isascii() or not digits.isdigit() or not 8 <= len(digits) <= 15 or digits.startswith('0'):
            return ''
        return f'tel:+{digits}'

    def __str__(self):
        return f'{self.reference} · {self.customer_name}'


class EnquiryActivity(models.Model):
    enquiry = models.ForeignKey(StaffEnquiry, on_delete=models.CASCADE, related_name='activity')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=12, choices=[('created', 'Created'), ('updated', 'Updated'), ('status', 'Status changed'), ('note', 'Staff note')])
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']


class Order(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = 'confirmed', 'Confirmed'
        PREPARING = 'preparing', 'Preparing'
        READY = 'ready', 'Ready'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    enquiry = models.OneToOneField(StaffEnquiry, on_delete=models.PROTECT, related_name='order')
    tracking_token = models.UUIDField(default=uuid4, unique=True, editable=False)
    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=20)
    product_code = models.CharField(max_length=24, blank=True)
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    fulfilment = models.CharField(max_length=12, choices=StaffEnquiry.Fulfilment.choices)
    preferred_date = models.DateField()
    delivery_address = models.TextField(max_length=1000, blank=True)
    card_message = models.TextField(max_length=500, blank=True)
    request_details = models.TextField(max_length=2000, blank=True)
    agreed_total = models.DecimalField(max_digits=9, decimal_places=2, validators=[MinValueValidator(0)])
    delivery_fee = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    revision = models.PositiveIntegerField(default=1, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['preferred_date', '-pk']
        constraints = [
            models.CheckConstraint(condition=models.Q(agreed_total__gte=0), name='order_total_nonnegative'),
            models.CheckConstraint(
                condition=models.Q(delivery_fee__isnull=True) | models.Q(
                    fulfilment='delivery', delivery_fee__gte=0, delivery_fee__lte=F('agreed_total'),
                ),
                name='order_delivery_fee_within_total',
            ),
        ]

    @property
    def reference(self):
        return f'ORD-{self.pk:05d}'

    @property
    def tracking_path(self):
        from django.urls import reverse
        return reverse('shop:order-tracking', args=[self.tracking_token])

    @property
    def flowers_subtotal(self):
        return self.agreed_total - (self.delivery_fee or Decimal('0.00'))

    @property
    def whatsapp_number(self):
        digits = self.customer_phone.removeprefix('+')
        if digits.isascii() and digits.isdigit() and 8 <= len(digits) <= 15 and not digits.startswith('0'):
            return digits
        return ''

    @property
    def paid_total(self):
        if 'received' in self.__dict__:
            return self.received
        return self.payments.filter(void__isnull=True).aggregate(total=models.Sum('amount'))['total'] or Decimal('0.00')

    @property
    def balance(self):
        return self.agreed_total - self.paid_total

    @property
    def payment_status(self):
        if self.balance == 0:
            return 'Paid'
        return 'Part paid' if self.paid_total else 'Unpaid'


class OrderActivity(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name='activity')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']


class Payment(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name='payments')
    amount = models.DecimalField(max_digits=9, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    method = models.CharField(max_length=12, choices=[('cash', 'Cash'), ('bank', 'Bank transfer'), ('other', 'Other')])
    received_on = models.DateField()
    reference = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=500, blank=True)
    submission_key = models.UUIDField(unique=True, editable=False)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name='payment_amount_positive')]


class PaymentVoid(models.Model):
    """Correct a recording error without rewriting the original payment. Not a refund."""
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name='void')
    reason = models.CharField(max_length=500)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
