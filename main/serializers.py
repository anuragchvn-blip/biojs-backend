from rest_framework import serializers
from .models import *

class DownloadSerializer(serializers.ModelSerializer):
    property = serializers.SerializerMethodField()

    def get_property(self, component):
        return component.downloads

    class Meta:
        model = Component
        fields = ('name', 'property', 'id', 'url_name')

class StarSerializer(serializers.ModelSerializer):
    property = serializers.SerializerMethodField()

    def get_property(self, component):
        return component.stars

    class Meta:
        model = Component
        fields = ('name', 'property', 'id', 'url_name')

class RecentComponentSerializer(serializers.ModelSerializer):
    property = serializers.SerializerMethodField()

    def get_property(self, component):
        return component.modified_time

    class Meta:
        model = Component
        fields = ('name', 'property', 'id', 'url_name')

class TopComponentSerializer(serializers.ModelSerializer):
    tags = serializers.SerializerMethodField()
    
    def get_tags(self, obj):
        # Use list comprehension for efficiency, assumes prefetch_related('tags')
        return [tag.name for tag in obj.tags.all()]
    
    class Meta:
        model = Component
        fields = ('name', 'tags', 'icon_url', 'downloads', 'stars', 
                  'modified_time', 'short_description', 'id', 'url_name', 'author')

class DetailComponentSerializer(serializers.ModelSerializer):
    tags = serializers.SerializerMethodField()
    github_url = serializers.SerializerMethodField()

    def get_tags(self, obj):
        # List comprehension is more Pythonic and efficient
        return [tag.name for tag in obj.tags.all()]

    def get_github_url(self, obj):
        if not obj.github_url:
            return ''
        
        # Convert GitHub API URL to web URL using regex pattern matching
        # Pattern matches: github.com/repos/{owner}/{repo} and extracts owner, repo
        import re
        match = re.search(r'github\.com/repos/([^/]+)/([^/?]+)', obj.github_url)
        if match:
            owner, repo = match.groups()
            return f'https://github.com/{owner}/{repo}'
        
        # Fallback to original logic if pattern doesn't match
        try:
            parts = obj.github_url.split('/')
            if len(parts) >= 6:
                return f'{parts[0]}//github.com/{parts[4]}/{parts[5].split("?")[0]}'
        except (IndexError, AttributeError):
            pass
        
        return ''

    class Meta:
        model = Component
        fields = (
            'name', 'stars', 'downloads', 'created_time', 'modified_time',
            'tags', 'icon_url', 'github_url', 'short_description', 'url_name',
            'commits', 'forks', 'watchers', 'no_of_contributors', 'open_issues',
            'version', 'author', 'license', 'github_update_time', 'latest_commit_hash',
        )

class BaseComponentSerializer(serializers.ModelSerializer):
    tags = serializers.SerializerMethodField()
    
    def get_tags(self, obj):
        # Efficient list comprehension, assumes prefetch_related('tags')
        return [tag.name for tag in obj.tags.all()]
    
    class Meta:
        model = Component
        fields = ('name', 'tags', 'id', 'url_name')

class ContributorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contributor
        fields = ('username', 'avatar_url')

class ContributionSerializer(serializers.ModelSerializer):
    contributor = ContributorSerializer(read_only=True)

    class Meta:
        model = Contribution
        fields = ('contributor', 'contributions', 'id')

class JSDependencySerializer(serializers.ModelSerializer):

    class Meta:
        model = JSDependency
        fields = ('js_url',)

class CSSDependencySerializer(serializers.ModelSerializer):

    class Meta:
        model = CSSDependency
        fields = ('css_url',)

class SniperDataSerializer(serializers.ModelSerializer):

    class Meta:
        model = SniperData
        fields = ('wzrd_url', 'no_browserify',)

class SnippetSerializer(serializers.ModelSerializer):

    class Meta:
        model = Snippet
        fields = ('url', 'name')