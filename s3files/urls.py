from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='index'),
    path('create_bucket/', views.create_bucket, name='create_bucket'),
    path('delete_bucket/', views.delete_bucket, name='delete_bucket'),
    path('create_folder/', views.create_folder, name='create_folder'),
    path('delete_folder/', views.delete_folder, name='delete_folder'),
    path('upload_file/', views.upload_file, name='upload_file'),
    path('delete_file/', views.delete_file, name='delete_file'),
    path('copy_move_file/', views.copy_move_file, name='copy_move_file'),
]