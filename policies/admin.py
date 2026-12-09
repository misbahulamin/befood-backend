from django.contrib import admin

from policies.models import PolicyItem, PolicyType


class PolicyItemInline(admin.TabularInline):
    model = PolicyItem
    extra = 0
    fields = (
        'title',
        'is_published',
        'sort_order',
        'public_id',
        'published_at',
    )
    readonly_fields = ('public_id', 'published_at')
    show_change_link = True


@admin.register(PolicyType)
class PolicyTypeAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'slug',
        'sort_order',
        'is_active',
        'public_id',
        'updated_at',
    )
    list_filter = ('is_active',)
    search_fields = ('name', 'slug', 'public_id')
    readonly_fields = ('public_id', 'created_at', 'updated_at')
    ordering = ('sort_order', 'created_at')
    prepopulated_fields = {'slug': ('name',)}
    inlines = [PolicyItemInline]


@admin.register(PolicyItem)
class PolicyItemAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'type',
        'is_published',
        'sort_order',
        'public_id',
        'published_at',
        'updated_at',
    )
    list_filter = ('is_published', 'type')
    search_fields = ('title', 'content', 'public_id')
    readonly_fields = (
        'public_id',
        'published_at',
        'created_at',
        'updated_at',
        'created_by',
        'updated_by',
    )
    ordering = ('type', 'sort_order', 'created_at')
    autocomplete_fields = ('type',)
