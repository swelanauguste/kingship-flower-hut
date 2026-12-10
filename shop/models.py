from urllib.parse import urlencode
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import F
from django.templatetags.static import static

class ProductCodeSequence(models.Model):
    """Keep allocated item numbers even after a product is deleted."""

    last_number = models.PositiveBigIntegerField(default=0)


class Product(models.Model):
    class Occasion(models.TextChoices):
        EVERYDAY = 'everyday', 'Just because'
        BIRTHDAY = 'birthday', 'Birthdays'
        LOVE = 'love', 'Love & romance'
        CELEBRATION = 'celebration', 'Celebrations'

    code = models.CharField(max_length=24, unique=True, editable=False, help_text='Automatically assigned item number for WhatsApp enquiries.')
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
    def whatsapp_url(self):
        message = f'Hi Flower Hunt! I’d like to enquire about item {self.code} — {self.name} (EC${self.price:.2f}). Is it available?'
        return f'https://wa.me/{settings.WHATSAPP_NUMBER}?{urlencode({"text": message})}'

    @property
    def enquiry_url(self):
        from django.urls import reverse
        return reverse('shop:whatsapp-product', args=[self.code])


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
