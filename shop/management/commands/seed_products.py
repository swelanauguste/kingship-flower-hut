from decimal import Decimal
from django.core.management.base import BaseCommand
from shop.models import Product

class Command(BaseCommand):
    help = 'Add the four reference arrangements without overwriting existing products.'

    def handle(self, *args, **options):
        entries = [
            ('FH-001', 'A Little Sunshine', 'A joyful mix of red roses, sunny yellow blooms and delicate pink accents, finished with a golden bow. A lovely way to brighten someone’s day.', '165', 'everyday', 'sunshine', 'A little joy', False),
            ('FH-002', 'Birthday Wishes', 'Soft pink and green blooms, peach roses and a playful birthday balloon. A celebration in a flower-filled keepsake container.', '170', 'birthday', 'birthday', 'Let’s celebrate', False),
            ('FH-003', 'Roses & Sweet Moments', 'Red and yellow roses nestled among delicate white flowers, golden wrapped chocolates and lush greenery. A beautiful gesture for someone special.', '425', 'love', 'roses', 'Something special', False),
            ('FH-004', 'Sunset in Bloom', 'Rich red roses, peach carnations and golden yellow accents, arranged in a keepsake hatbox with an orange ribbon. Warm, vibrant and full of heart.', '165', 'celebration', 'sunset', 'The bright side', True),
        ]
        for index, (code, name, description, price, occasion, image, label, featured) in enumerate(entries):
            _, created = Product.objects.get_or_create(code=code, defaults={'name': name, 'description': description, 'price': Decimal(price), 'occasion': occasion, 'reference_image': f'images/{image}.png', 'image_style': image, 'label': label, 'featured': featured, 'display_order': index})
            self.stdout.write(f'{"Added" if created else "Kept"} {code}')
