from django.urls import path
from . import staff_views, views
app_name = 'shop'
urlpatterns = [
    path('', views.catalogue, name='catalogue'),
    path('flowers/<str:code>/', views.product_detail, name='product'),
    path('staff/login/', staff_views.StaffLoginView.as_view(), name='staff-login'),
    path('staff/logout/', staff_views.staff_logout, name='staff-logout'),
    path('staff/', staff_views.staff_products, name='staff-products'),
    path('staff/flowers/new/', staff_views.staff_product_form, name='staff-product-create'),
    path('staff/flowers/<int:pk>/edit/', staff_views.staff_product_form, name='staff-product-update'),
    path('staff/flowers/<int:pk>/delete/', staff_views.staff_product_delete, name='staff-product-delete'),
]
