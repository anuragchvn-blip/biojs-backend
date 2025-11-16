from django.shortcuts import render
from .serializers import *
from rest_framework.renderers import JSONRenderer
from management.commands.updatecomponents import send_GET_request
from django.http import JsonResponse, HttpResponseServerError
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse
import urllib, json
from django.core.management import call_command
from django.core.serializers import serialize
from django.views.decorators.clickjacking import xframe_options_exempt
from django.core.paginator import Paginator, EmptyPage
import numpy as np

def index(request):
    from django.core.cache import cache
    
    # Cache for 15 minutes to reduce database load
    cache_key = 'index_homepage_data_v1'
    cached_data = cache.get(cache_key)
    if cached_data:
        return JsonResponse(cached_data)
    
    # Optimize queries: use only() to fetch minimal fields
    top_downloaded = Component.objects.only(
        'name', 'id', 'downloads', 'url_name'
    ).order_by('-downloads')[:3]
    
    top_starred = Component.objects.only(
        'name', 'id', 'stars', 'url_name'
    ).order_by('-stars')[:3]
    
    recent = Component.objects.only(
        'name', 'id', 'modified_time', 'url_name'
    ).order_by('-modified_time')[:3]
    
    data = {
        'top_dl_components': DownloadSerializer(top_downloaded, many=True).data,
        'top_starred_components': StarSerializer(top_starred, many=True).data,
        'most_recent_components': RecentComponentSerializer(recent, many=True).data,
    }
    
    cache.set(cache_key, data, 60 * 15)  # Cache for 15 minutes
    return JsonResponse(data)

def all_components(request):
    from django.core.cache import cache
    
    # Cache for 1 hour - data doesn't change frequently
    cache_key = 'all_components_list_v1'
    cached_data = cache.get(cache_key)
    if cached_data:
        return JsonResponse(cached_data)
    
    # Prefetch tags to avoid N+1 in serializer
    components = Component.objects.prefetch_related('tags').only('name', 'id', 'url_name')
    data = {'all_components': BaseComponentSerializer(components, many=True).data}
    
    cache.set(cache_key, data, 60 * 60)  # Cache for 1 hour
    return JsonResponse(data)

def top_components(request):
    from django.core.cache import cache
    
    # Cache for 30 minutes
    cache_key = 'top_10_components_v1'
    cached_data = cache.get(cache_key)
    if cached_data:
        return JsonResponse(cached_data)
    
    # Prefetch tags to avoid N+1 queries in TopComponentSerializer
    top_10 = Component.objects.prefetch_related('tags').order_by('-stars')[:10]
    data = {'top_components': TopComponentSerializer(top_10, many=True).data}
    
    cache.set(cache_key, data, 60 * 30)  # Cache for 30 minutes
    return JsonResponse(data)

def components(request):
    # Validate and cap input to prevent DoS attacks
    try:
        size = min(max(int(request.GET.get('size', 20)), 1), 100)  # Cap at 100
        page = max(int(request.GET.get('page', 1)), 1)
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Invalid size or page parameter'}, status=400)
    
    # Prefetch tags to avoid N+1 queries in serializer
    components_list = Component.objects.prefetch_related('tags').order_by('-modified_time')
    paginator = Paginator(components_list, size)
    
    try:
        currentPage = paginator.page(page)
        serialised = TopComponentSerializer(currentPage, many=True)
        components = serialised.data
    except EmptyPage:
        components = []
    
    return JsonResponse({'components': components})

def component_details(request, url_name):
    # Performance optimization: Use Django's select_related/prefetch_related
    # to reduce database queries from 50+ to 4-5 by fetching related objects in bulk
    try:
        component = Component.objects.select_related('sniperdata').prefetch_related(
            'contributions__contributor',
            'jsdependency_set',
            'cssdependency_set',
            'tags',
            'sniperdata__snippet_set'
        ).get(url_name=url_name)
    except Component.DoesNotExist:
        return JsonResponse({'error': 'Component not found'}, status=404)
    
    details = DetailComponentSerializer(component, context={'request': request})
    contributions = ContributionSerializer(component.contributions.all(), many=True)
    js_dependencies = JSDependencySerializer(component.jsdependency_set.all(), many=True)
    css_dependencies = CSSDependencySerializer(component.cssdependency_set.all(), many=True)
    
    response_data = {
        'details': details.data,
        'contributors': contributions.data,
        'js_dependencies': js_dependencies.data,
        'css_dependencies': css_dependencies.data,
    }
    
    # Handle optional sniper data
    if hasattr(component, 'sniperdata') and component.sniperdata:
        response_data['sniper_data'] = SniperDataSerializer(component.sniperdata).data
        response_data['snippets'] = SnippetSerializer(
            component.sniperdata.snippet_set.all(), many=True
        ).data
    
    return JsonResponse(response_data)

@xframe_options_exempt
def render_visualization(request, url_name, visualization_name):
    import logging
    from urllib.parse import urlparse
    logger = logging.getLogger(__name__)
    
    try:
        component = Component.objects.select_related('sniperdata').prefetch_related(
            'jsdependency_set', 'cssdependency_set'
        ).get(url_name=url_name)
    except Component.DoesNotExist:
        return HttpResponseServerError('Component not found')
    
    if not hasattr(component, 'sniperdata') or not component.sniperdata:
        return HttpResponseServerError('No visualization data available')
    
    try:
        snippet = Snippet.objects.get(sniperData=component.sniperdata, name=visualization_name)
    except Snippet.DoesNotExist:
        return HttpResponseServerError('Visualization not found')
    
    # Prevent Server-Side Request Forgery (SSRF): validate URL scheme
    parsed_url = urlparse(snippet.url)
    if parsed_url.scheme not in ['https']:
        logger.error(f'Blocked non-HTTPS URL: {snippet.url}')
        return HttpResponseServerError('Invalid snippet URL scheme')
    
    # Validate it's from allowed domains (CDN only)
    allowed_domains = ['cdn.jsdelivr.net', 'unpkg.com', 'cdnjs.cloudflare.com']
    if not any(domain in parsed_url.netloc for domain in allowed_domains):
        logger.error(f'Blocked URL from untrusted domain: {snippet.url}')
        return HttpResponseServerError('Snippet must be from trusted CDN')
    
    try:
        response = send_GET_request(snippet.url)
        script = response.read()
    except Exception as e:
        logger.error(f'Failed to fetch snippet: {e}')
        return HttpResponseServerError('Failed to load visualization script')
    
    serializer = DetailComponentSerializer(component).data
    component_data = JSONRenderer().render(serializer)
    js_deps_json = serialize('json', list(component.jsdependency_set.all()))
    css_deps_json = serialize('json', list(component.cssdependency_set.all()))
    
    context = {
        'component': component_data,
        'js_dependencies': js_deps_json,
        'css_dependencies': css_deps_json,
        'snippet': snippet,
        'snippet_script': script,
        'sniper_data': component.sniperdata,
        'no_browserify': component.sniperdata.no_browserify
    }
    
    return render(request, 'main/visualizations.html', context)

@staff_member_required
def update_data(request):
    from django.core.cache import cache
    
    # Clear all cached data before update
    cache.delete_many([
        'index_homepage_data_v1',
        'all_components_list_v1',
        'top_10_components_v1',
    ])
    
    # Run update in background to avoid timeout (placeholder for async implementation)
    call_command('updatecomponents')
    
    # Clear cache again after update
    cache.clear()
    
    return HttpResponse("Database update initiated. Cache cleared.")

def generate_random_snippets(request):
    count_param = request.GET.get('q')
    if not count_param:
        return JsonResponse({'error': 'Missing required parameter: q'}, status=400)
    
    try:
        count = int(count_param)
        if count <= 0:
            return JsonResponse({'error': 'Parameter q must be positive'}, status=400)
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Parameter q must be a valid integer'}, status=400)
    
    # Query once and cache count
    components = Component.objects.filter(sniperdata__isnull=False)
    total_count = components.count()
    
    if count > total_count:
        return JsonResponse({
            'error': f'Parameter q ({count}) exceeds available components ({total_count})'
        }, status=400)
    
    # Convert queryset to list for numpy, limit to reasonable size
    count = min(count, 50)  # Cap at 50 for performance
    component_list = list(components[:total_count])
    selected = np.random.choice(component_list, count, replace=False)
    
    return JsonResponse({'components': BaseComponentSerializer(selected, many=True).data})