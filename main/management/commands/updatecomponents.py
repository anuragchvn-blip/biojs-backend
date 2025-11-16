from django.core.management import BaseCommand
import urllib2, json, urllib, base64
from main.models import *
try:
    from biojs.settings import GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET
except:
    print('ERROR: Could not load config!')
    GITHUB_CLIENT_ID = ''
    GITHUB_CLIENT_SECRET = ''
from datetime import datetime
import pytz
import ast
import re

# Get sniper data
'''
https://rawgit.com/cytoscape/cytoscape.js/master/package.json
"sniper" key, has "js" and "css". Search for "first"
'''

def get_npm_data():
    # response = urllib2.urlopen()
    hdr = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.11 (KHTML, like Gecko) Chrome/23.0.1271.64 Safari/537.11'}
    req = urllib2.Request("http://registry.npmjs.com/-/v1/search?text=keywords:biojs,bionode&size=500", headers=hdr)
    # req = urllib2.Request("http://registry.npmjs.com/-/v1/search?text=biojs-vis-msa&size=1", headers=hdr)
    response = urllib2.urlopen(req)
    data = json.load(response)
    return data

def get_npm_downloads(url):
    package=url.split('/')[-1]
    # dateRange='1980-02-12:'+str(datetime.date(datetime.now()))
    dateRange='last-week'
    url='https://api.npmjs.org/downloads/range/'+dateRange+'/'+package
    hdr = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.11 (KHTML, like Gecko) Chrome/23.0.1271.64 Safari/537.11'}
    req = urllib2.Request(url, headers=hdr)
    response = urllib2.urlopen(req)
    data = json.load(response)
    download_count=0
    for i in data['downloads']:
        download_count+=i['downloads']
    return download_count

def send_GET_request(url, user=None, password=None):
    request = urllib2.Request(url)
    if (user is not None and password is not None):
        base64string = base64.encodestring('%s:%s' % (user, password)).replace('\n', '')
        request.add_header('Authorization', 'Basic %s' % base64string)
    return urllib2.urlopen(request)

def create_jsdelivr_link(owner, repo, file_path, commit=None):
    return str('https://cdn.jsdelivr.net/gh/' + owner + '/' + repo + ('@' + commit if commit else '') + file_path)

def is_absolute_dependency(dep):
    return re.match('^(?:[a-z]+:)?//', dep) is not None

def get_owner_and_repo_from_github_url(url):
    split_url = url.split('?')[0].split('/')
    return split_url[4], split_url[5]

### store the dependency urls and snippet urls
def update_visualizations(component, commit_hash, test=False):
    owner, repo_name = get_owner_and_repo_from_github_url(component.github_url)
    try:
        url = create_jsdelivr_link(owner, repo_name, '/package.json', commit_hash)
        response = send_GET_request(url)
        package = json.load(response)
        sniper_data = package["sniper"]
    except KeyError:
        print('No sniper info in ', repo_name)
        return
    buildJS = sniper_data.get('buildJS', [])
    js = sniper_data.get('js', [])
    buildCSS = sniper_data.get('buildCSS', [])
    css = sniper_data.get('css', [])
    # Move absolute links from js to buildJS and same for css
    buildJS = buildJS + filter(lambda l: is_absolute_dependency(l), js)
    js = filter(lambda l: not is_absolute_dependency(l), js)
    buildCSS = buildCSS + filter(lambda l: is_absolute_dependency(l), css)
    css = filter(lambda l: not is_absolute_dependency(l), css)
    # Save to db
    for dep in buildJS:
        JSDependency.objects.create(component=component, js_url=dep, sniper_data_value=dep)
    for dep in buildCSS:
        CSSDependency.objects.create(component=component, css_url=dep, sniper_data_value=dep)

    sniperData, created = SniperData.objects.get_or_create(component=component)
    if 'noBrowserify' in sniper_data:
        sniperData.no_browserify = sniper_data['noBrowserify']
    elif len(js) == 0 and len(css) == 0:
        sniperData.no_browserify = True

    sniperData.wzrd_url = '#' if sniperData.no_browserify else 'https://wzrd.in/bundle/' + component.name
    if 'snippets' in sniper_data:
        sniperData.snippets_dir_name = sniper_data['snippets'][0]
    sniperData.save()

    ### For Snippets URLs
    try:
        url = str('https://api.github.com/repos/' + owner + '/' + repo_name + '/contents/' + sniperData.snippets_dir_name + '?ref=master')
        if not test:
            print(url)
        snippets_data = send_GET_request(url, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET)
        snippets = json.load(snippets_data)
        filtered_snippets = filter(lambda s: s['name'].endswith('.js'), snippets)
    except Exception as e:
        print('ERROR: Something went wrong getting snippets data!')
        print(e)


    for snip in filtered_snippets:
        try:
            url = create_jsdelivr_link(owner, repo_name, str('/' + sniperData.snippets_dir_name + '/' + snip['name']), commit_hash)
            name = snip.get('name', '').split('.')[0]
            Snippet.objects.update_or_create(name=name, url=url, sniperData=sniperData)
        except Exception as e:
            print('ERROR: Something went wrong creating a new Snippet')
            print(e)

class Command(BaseCommand):
    # during --help
    help = "Command to update the details of all the components from Github"

    def handle(self, *args, **options):
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            all_components = get_npm_data()['objects']
        except Exception as e:
            logger.error(f'Failed to fetch NPM data: {e}')
            return
        
        for component in all_components:
            component_data = component['package']
            component_name = component_data.get('name')
            
            if not component_name:
                logger.warning('Skipping component with no name')
                continue
            
            # Use get_or_create for atomic operation
            _component, created = Component.objects.get_or_create(
                name=component_name,
                defaults={'url_name': component_name.replace(' ', '-').replace('/', '-').replace('@', '').replace('.', '-').lower()}
            )
            logger.info(f"{'Created' if created else 'Updating'} component: {_component.name}")
            
            # Update version safely
            _component.version = component_data.get('version')
            _component.short_description = component_data.get('description')
            
            # Process tags efficiently with get_or_create
            keywords = component_data.get('keywords', [])
            if keywords:
                for keyword in keywords[:20]:  # Limit to 20 tags
                    if keyword and len(keyword) <= 100:  # Validate tag
                        tag, _ = Tag.objects.get_or_create(name=keyword)
                        _component.tags.add(tag)
            
            # Parse date with proper error handling
            date_str = component_data.get('date')
            if date_str:
                try:
                    req_date = datetime.strptime(date_str, "%Y-%m-%dT%H:%M:%S.%fZ")
                    _component.modified_time = pytz.utc.localize(req_date)
                except ValueError as e:
                    logger.warning(f'Invalid date format for {component_name}: {e}')
            
            # Extract links safely
            links = component_data.get('links', {})
            _component.npm_url = links.get('npm')
            _component.homepage_url = links.get('homepage')
            
            # Parse GitHub URL more robustly
            repo_url = links.get('repository', '')
            if repo_url and 'github.com' in repo_url:
                import re
                match = re.search(r'github\.com/([^/]+)/([^/?#]+)', repo_url)
                if match:
                    owner, repo = match.groups()
                    _component.github_url = f'https://api.github.com/repos/{owner}/{repo}'
            
            # Extract author info safely
            author_data = component_data.get('author', {})
            if isinstance(author_data, dict):
                _component.author = author_data.get('name')
                _component.author_email = author_data.get('email')
            
            _component.save()

            if _component.github_url:
                logger.info(f'Fetching GitHub data: {_component.github_url}')
                try:
                    response = send_GET_request(_component.github_url, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET)
                    github_data = json.load(response)
                except urllib2.HTTPError as e:
                    logger.error(f'HTTP error fetching GitHub data for {component_name}: {e.code}')
                    if e.code == 404:
                        logger.warning(f'Repository not found: {_component.github_url}')
                    elif e.code == 403:
                        logger.error('GitHub API rate limit exceeded')
                    continue
                except Exception as e:
                    logger.error(f'Unexpected error accessing GitHub for {component_name}: {e}')
                    continue
                # Extract GitHub stats safely with .get()
                _component.stars = github_data.get('stargazers_count', 0)
                _component.forks = github_data.get('forks', 0)
                _component.watchers = github_data.get('subscribers_count', 0)
                _component.open_issues = github_data.get('open_issues', 0)
                
                # Extract owner avatar URL safely
                owner = github_data.get('owner', {})
                if isinstance(owner, dict):
                    _component.icon_url = owner.get('avatar_url')
                
                # Extract license safely
                license_data = github_data.get('license')
                if license_data and isinstance(license_data, dict):
                    _component.license = license_data.get('name')
                
                # Parse created_at date
                created_str = github_data.get('created_at')
                if created_str:
                    try:
                        req_date = datetime.strptime(created_str, "%Y-%m-%dT%H:%M:%SZ")
                        _component.created_time = pytz.utc.localize(req_date)
                    except ValueError as e:
                        logger.warning(f'Invalid created_at date for {component_name}: {e}')
                
                # Parse updated_at date
                updated_str = github_data.get('updated_at')
                if updated_str:
                    try:
                        req_date = datetime.strptime(updated_str, "%Y-%m-%dT%H:%M:%SZ")
                        aware_date = pytz.utc.localize(req_date)
                        _component.github_update_time = aware_date
                    except ValueError as e:
                        logger.warning(f'Invalid updated_at date for {component_name}: {e}')
                
                # Fetch latest commit hash
                commits_url = github_data.get('commits_url', '').split('{')[0]
                if commits_url:
                    try:
                        response = send_GET_request(commits_url, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET)
                        commits = json.load(response)
                        if commits and isinstance(commits, list):
                            _component.latest_commit_hash = commits[0].get('sha')
                    except urllib2.HTTPError as e:
                        logger.warning(f'Failed to fetch commits for {component_name}: {e.code}')
                    except Exception as e:
                        logger.warning(f'Error getting commit hash for {component_name}: {e}')
                
                # Update visualizations if we have commit hash
                if _component.latest_commit_hash:
                    try:
                        update_visualizations(_component, _component.latest_commit_hash)
                    except Exception as e:
                        logger.warning(f'Error updating visualizations for {component_name}: {e}')
                _component.save()
                
                # Fetch contributors
                contributors_url = github_data.get('contributors_url')
                if not contributors_url:
                    continue
                
                logger.info(f'Fetching contributors: {contributors_url}')
                try:
                    response = send_GET_request(contributors_url, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET)
                    contributors_data = json.load(response)
                except urllib2.HTTPError as e:
                    logger.warning(f'Failed to fetch contributors for {component_name}: {e.code}')
                    continue
                except Exception as e:
                    logger.error(f'Error fetching contributors for {component_name}: {e}')
                    continue
                
                if not isinstance(contributors_data, list):
                    logger.warning(f'Invalid contributors data for {component_name}')
                    continue
                
                total_commits = 0
                contributor_count = 0
                
                for contributor in contributors_data:
                    username = contributor.get('login')
                    avatar_url = contributor.get('avatar_url')
                    contribution_count = contributor.get('contributions', 0)
                    
                    if not username:
                        continue
                    
                    # Use get_or_create for atomic operation
                    _contributor, _ = Contributor.objects.get_or_create(
                        username=username,
                        defaults={'avatar_url': avatar_url}
                    )
                    
                    # Update or create contribution record
                    _contribution, created = Contribution.objects.update_or_create(
                        component=_component,
                        contributor=_contributor,
                        defaults={'contributions': contribution_count}
                    )
                    
                    total_commits += contribution_count
                    contributor_count += 1
                
                # Fetch NPM download stats
                if _component.npm_url:
                    try:
                        _component.downloads = get_npm_downloads(_component.npm_url)
                    except Exception as e:
                        logger.warning(f'Failed to get download stats for {component_name}: {e}')
                
                _component.commits = total_commits
                _component.no_of_contributors = contributor_count
                _component.save()
                
                logger.info(f'Successfully updated {component_name}')
