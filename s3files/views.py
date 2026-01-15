import os
import boto3
from django.shortcuts import render, redirect
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages
from botocore.exceptions import ClientError
import mimetypes


def get_s3_client():
    """Create and return an S3 client using credentials from settings"""
    from django.conf import settings
    
    # In production, these should be set in environment variables
    aws_access_key_id = getattr(settings, 'AWS_ACCESS_KEY_ID', '')
    aws_secret_access_key = getattr(settings, 'AWS_SECRET_ACCESS_KEY', '')
    region_name = getattr(settings, 'AWS_S3_REGION_NAME', 'us-east-1')
    
    if aws_access_key_id and aws_secret_access_key:
        s3_client = boto3.client(
            's3',
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
            region_name=region_name
        )
    else:
        # If no credentials provided, try using IAM roles or environment variables
        s3_client = boto3.client('s3', region_name=region_name)
        
    return s3_client


def index(request):
    """Main page showing S3 buckets and contents"""
    s3_client = get_s3_client()
    
    try:
        # List all buckets
        response = s3_client.list_buckets()
        buckets = response['Buckets']
        
        # If a bucket is selected, show its contents
        selected_bucket = request.GET.get('bucket', '')
        folder_path = request.GET.get('folder', '')
        
        bucket_contents = []
        if selected_bucket:
            # List objects in the selected bucket
            prefix = folder_path
            if prefix and not prefix.endswith('/'):
                prefix += '/'
                
            response = s3_client.list_objects_v2(
                Bucket=selected_bucket,
                Prefix=prefix,
                Delimiter='/'
            )
            
            # Process objects and folders separately
            objects = []
            folders = []
            
            if 'Contents' in response:
                for obj in response['Contents']:
                    # Skip the folder itself
                    if obj['Key'] != prefix:
                        # Determine if it's a file or a folder
                        key = obj['Key']
                        if key.endswith('/'):
                            folders.append({
                                'name': key[:-1].split('/')[-1],
                                'full_path': key[:-1],
                                'size': '-',
                                'last_modified': obj['LastModified'].strftime('%Y-%m-%d %H:%M:%S'),
                                'type': 'folder'
                            })
                        else:
                            objects.append({
                                'name': key.split('/')[-1],
                                'full_path': key,
                                'size': obj['Size'],
                                'last_modified': obj['LastModified'].strftime('%Y-%m-%d %H:%M:%S'),
                                'type': 'file'
                            })
            
            if 'CommonPrefixes' in response:
                for prefix_obj in response['CommonPrefixes']:
                    folder_name = prefix_obj['Prefix'].rstrip('/').split('/')[-1]
                    folders.append({
                        'name': folder_name,
                        'full_path': prefix_obj['Prefix'].rstrip('/'),
                        'size': '-',
                        'last_modified': '-',
                        'type': 'folder'
                    })
            
            bucket_contents = sorted(folders, key=lambda x: x['name']) + sorted(objects, key=lambda x: x['name'])
        
        context = {
            'buckets': buckets,
            'selected_bucket': selected_bucket,
            'folder_path': folder_path,
            'bucket_contents': bucket_contents,
            'current_path_parts': folder_path.split('/') if folder_path else []
        }
        
        return render(request, 's3files/index.html', context)
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        error_message = e.response['Error']['Message']
        messages.error(request, f'AWS Error ({error_code}): {error_message}')
        return render(request, 's3files/index.html', {'buckets': [], 'bucket_contents': []})


@csrf_exempt
def create_bucket(request):
    """Create a new S3 bucket"""
    if request.method == 'POST':
        bucket_name = request.POST.get('bucket_name', '').strip()
        
        if not bucket_name:
            messages.error(request, 'Bucket name is required.')
            return redirect('index')
        
        s3_client = get_s3_client()
        
        try:
            # Create bucket with proper region configuration
            from django.conf import settings
            region_name = getattr(settings, 'AWS_S3_REGION_NAME', 'us-east-1')
            
            # For us-east-1, no LocationConstraint is needed
            # For other regions, we need to specify it
            if region_name == 'us-east-1':
                s3_client.create_bucket(Bucket=bucket_name)
            else:
                s3_client.create_bucket(
                    Bucket=bucket_name,
                    CreateBucketConfiguration={'LocationConstraint': region_name}
                )
            messages.success(request, f'Bucket "{bucket_name}" created successfully.')
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_message = e.response['Error']['Message']
            messages.error(request, f'Failed to create bucket: {error_code} - {error_message}')
        
        return redirect('index')
    
    return redirect('index')


@csrf_exempt
def delete_bucket(request):
    """Delete an S3 bucket"""
    if request.method == 'POST':
        bucket_name = request.POST.get('bucket_name', '').strip()
        
        if not bucket_name:
            messages.error(request, 'Bucket name is required.')
            return redirect('index')
        
        s3_client = get_s3_client()
        
        try:
            # First, delete all objects in the bucket
            paginator = s3_client.get_paginator('list_objects_v2')
            pages = paginator.paginate(Bucket=bucket_name)
            
            delete_keys = []
            for page in pages:
                if 'Contents' in page:
                    for obj in page['Contents']:
                        delete_keys.append({'Key': obj['Key']})
                        
                    # Delete objects in batches of 1000
                    if len(delete_keys) >= 1000:
                        s3_client.delete_objects(
                            Bucket=bucket_name,
                            Delete={'Objects': delete_keys}
                        )
                        delete_keys = []
            
            # Delete remaining objects if any
            if delete_keys:
                s3_client.delete_objects(
                    Bucket=bucket_name,
                    Delete={'Objects': delete_keys}
                )
            
            # Now delete the empty bucket
            s3_client.delete_bucket(Bucket=bucket_name)
            messages.success(request, f'Bucket "{bucket_name}" deleted successfully.')
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_message = e.response['Error']['Message']
            messages.error(request, f'Failed to delete bucket: {error_code} - {error_message}')
        
        return redirect('index')
    
    return redirect('index')


@csrf_exempt
def create_folder(request):
    """Create a new folder in S3 (by creating an empty object with trailing slash)"""
    if request.method == 'POST':
        bucket_name = request.POST.get('bucket_name', '').strip()
        folder_path = request.POST.get('folder_path', '').strip()
        new_folder_name = request.POST.get('new_folder_name', '').strip()
        
        if not bucket_name or not new_folder_name:
            messages.error(request, 'Bucket name and folder name are required.')
            return redirect('index')
        
        s3_client = get_s3_client()
        
        # Construct the full folder path
        full_path = ''
        if folder_path:
            full_path = f"{folder_path}/"
        full_path += f"{new_folder_name}/"
        
        try:
            # Create an empty object with a trailing slash to represent a folder
            s3_client.put_object(
                Bucket=bucket_name,
                Key=full_path,
                Body=b''
            )
            messages.success(request, f'Folder "{new_folder_name}" created successfully.')
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_message = e.response['Error']['Message']
            messages.error(request, f'Failed to create folder: {error_code} - {error_message}')
        
        # Redirect back to the same folder
        if folder_path:
            return redirect(f'/?bucket={bucket_name}&folder={folder_path}')
        else:
            return redirect(f'/?bucket={bucket_name}')
    
    return redirect('index')


@csrf_exempt
def delete_folder(request):
    """Delete a folder and all its contents"""
    if request.method == 'POST':
        bucket_name = request.POST.get('bucket_name', '').strip()
        folder_path = request.POST.get('folder_path', '').strip()
        
        if not bucket_name or not folder_path:
            messages.error(request, 'Bucket name and folder path are required.')
            return redirect('index')
        
        s3_client = get_s3_client()
        
        # Ensure the folder path ends with a slash
        if not folder_path.endswith('/'):
            folder_path += '/'
        
        try:
            # List all objects with the given prefix
            paginator = s3_client.get_paginator('list_objects_v2')
            pages = paginator.paginate(
                Bucket=bucket_name,
                Prefix=folder_path
            )
            
            delete_keys = []
            for page in pages:
                if 'Contents' in page:
                    for obj in page['Contents']:
                        delete_keys.append({'Key': obj['Key']})
                        
                    # Delete objects in batches of 1000
                    if len(delete_keys) >= 1000:
                        s3_client.delete_objects(
                            Bucket=bucket_name,
                            Delete={'Objects': delete_keys}
                        )
                        delete_keys = []
            
            # Delete remaining objects if any
            if delete_keys:
                s3_client.delete_objects(
                    Bucket=bucket_name,
                    Delete={'Objects': delete_keys}
                )
            
            messages.success(request, f'Folder "{folder_path}" and its contents deleted successfully.')
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_message = e.response['Error']['Message']
            messages.error(request, f'Failed to delete folder: {error_code} - {error_message}')
        
        # Redirect back to parent folder
        parent_folder = '/'.join(folder_path.split('/')[:-2])
        if parent_folder:
            return redirect(f'/?bucket={bucket_name}&folder={parent_folder}')
        else:
            return redirect(f'/?bucket={bucket_name}')
    
    return redirect('index')


@csrf_exempt
def upload_file(request):
    """Upload a file to S3"""
    if request.method == 'POST' and request.FILES.get('file'):
        uploaded_file = request.FILES['file']
        bucket_name = request.POST.get('bucket_name', '').strip()
        folder_path = request.POST.get('folder_path', '').strip()
        
        if not bucket_name:
            messages.error(request, 'Bucket name is required.')
            return redirect('index')
        
        s3_client = get_s3_client()
        
        # Construct the full file path
        full_path = ''
        if folder_path:
            full_path = f"{folder_path}/"
        full_path += uploaded_file.name
        
        try:
            # Upload file to S3
            s3_client.upload_fileobj(
                uploaded_file,
                bucket_name,
                full_path,
                ExtraArgs={
                    'ContentType': mimetypes.guess_type(uploaded_file.name)[0] or 'binary/octet-stream'
                }
            )
            messages.success(request, f'File "{uploaded_file.name}" uploaded successfully.')
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_message = e.response['Error']['Message']
            messages.error(request, f'Failed to upload file: {error_code} - {error_message}')
        
        # Redirect back to the same folder
        if folder_path:
            return redirect(f'/?bucket={bucket_name}&folder={folder_path}')
        else:
            return redirect(f'/?bucket={bucket_name}')
    
    return redirect('index')


@csrf_exempt
def delete_file(request):
    """Delete a file from S3"""
    if request.method == 'POST':
        bucket_name = request.POST.get('bucket_name', '').strip()
        file_path = request.POST.get('file_path', '').strip()
        
        if not bucket_name or not file_path:
            messages.error(request, 'Bucket name and file path are required.')
            return redirect('index')
        
        s3_client = get_s3_client()
        
        try:
            # Delete the file
            s3_client.delete_object(
                Bucket=bucket_name,
                Key=file_path
            )
            messages.success(request, f'File "{file_path.split("/")[-1]}" deleted successfully.')
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_message = e.response['Error']['Message']
            messages.error(request, f'Failed to delete file: {error_code} - {error_message}')
        
        # Redirect back to the same folder
        folder_path = '/'.join(file_path.split('/')[:-1]) if '/' in file_path else ''
        if folder_path:
            return redirect(f'/?bucket={bucket_name}&folder={folder_path}')
        else:
            return redirect(f'/?bucket={bucket_name}')
    
    return redirect('index')


@csrf_exempt
def copy_move_file(request):
    """Copy or move a file within S3"""
    if request.method == 'POST':
        action = request.POST.get('action', 'copy')  # 'copy' or 'move'
        bucket_name = request.POST.get('bucket_name', '').strip()
        source_path = request.POST.get('source_path', '').strip()
        destination_path = request.POST.get('destination_path', '').strip()
        
        if not bucket_name or not source_path or not destination_path:
            messages.error(request, 'All fields (bucket, source path, destination path) are required.')
            return redirect('index')
        
        s3_client = get_s3_client()
        
        try:
            # Copy the file to the destination
            copy_source = {
                'Bucket': bucket_name,
                'Key': source_path
            }
            
            s3_client.copy_object(
                CopySource=copy_source,
                Bucket=bucket_name,
                Key=destination_path
            )
            
            if action == 'move':
                # If moving, delete the original file
                s3_client.delete_object(
                    Bucket=bucket_name,
                    Key=source_path
                )
                messages.success(request, f'File moved from "{source_path}" to "{destination_path}" successfully.')
            else:
                messages.success(request, f'File copied from "{source_path}" to "{destination_path}" successfully.')
                
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_message = e.response['Error']['Message']
            action_word = 'move' if action == 'move' else 'copy'
            messages.error(request, f'Failed to {action_word} file: {error_code} - {error_message}')
        
        # Redirect to the destination folder
        dest_folder = '/'.join(destination_path.split('/')[:-1]) if '/' in destination_path else ''
        if dest_folder:
            return redirect(f'/?bucket={bucket_name}&folder={dest_folder}')
        else:
            return redirect(f'/?bucket={bucket_name}')
    
    return redirect('index')