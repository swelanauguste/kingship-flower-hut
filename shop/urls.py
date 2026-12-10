from django.urls import path
from . import enquiry_views, insights_views, staff_enquiry_views, staff_views, views
app_name = 'shop'
urlpatterns = [
    path('', views.catalogue, name='catalogue'),
    path('robots.txt', views.robots, name='robots'),
    path('sitemap.xml', views.sitemap, name='sitemap'),
    path('privacy/', views.privacy, name='privacy'),
    path('go/whatsapp/', views.whatsapp_general, name='whatsapp-general'),
    path('go/whatsapp/<str:code>/', views.whatsapp_product, name='whatsapp-product'),
    path('flowers/<str:code>/', views.product_detail, name='product'),
    path('flowers/<str:code>/enquire/', enquiry_views.enquiry, name='enquiry'),
    path('flowers/<str:code>/enquire/open/', enquiry_views.open_whatsapp, name='enquiry-open'),
    path('staff/login/', staff_views.StaffLoginView.as_view(), name='staff-login'),
    path('staff/logout/', staff_views.staff_logout, name='staff-logout'),
    path('staff/', staff_views.staff_products, name='staff-products'),
    path('staff/enquiries/', staff_enquiry_views.enquiry_list, name='staff-enquiries'),
    path('staff/enquiries/new/', staff_enquiry_views.enquiry_form, name='staff-enquiry-create'),
    path('staff/enquiries/<int:pk>/', staff_enquiry_views.enquiry_detail, name='staff-enquiry-detail'),
    path('staff/enquiries/<int:pk>/edit/', staff_enquiry_views.enquiry_form, name='staff-enquiry-update'),
    path('staff/enquiries/<int:pk>/status/', staff_enquiry_views.enquiry_status, name='staff-enquiry-status'),
    path('staff/enquiries/<int:pk>/notes/', staff_enquiry_views.enquiry_note, name='staff-enquiry-note'),
    path('staff/insights/', insights_views.insights, name='staff-insights'),
    path('staff/flowers/new/', staff_views.staff_product_form, name='staff-product-create'),
    path('staff/flowers/<int:pk>/edit/', staff_views.staff_product_form, name='staff-product-update'),
    path('staff/flowers/<int:pk>/delete/', staff_views.staff_product_delete, name='staff-product-delete'),
]
