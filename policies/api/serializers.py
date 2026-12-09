from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.text import slugify
from rest_framework import serializers

from policies.models import PolicyItem, PolicyType
from policies.services import apply_publish_state, sanitize_policy_content, visible_text


def _raise_drf(exc: DjangoValidationError) -> None:
    if hasattr(exc, 'message_dict'):
        raise serializers.ValidationError(exc.message_dict) from exc
    raise serializers.ValidationError({'detail': list(exc.messages)}) from exc


def _user_public_label(user) -> str | None:
    if user is None:
        return None
    full_name = (getattr(user, 'get_full_name', lambda: '')() or '').strip()
    if full_name:
        return full_name
    return getattr(user, 'username', None) or getattr(user, 'email', None)


class PolicyTypeAdminSerializer(serializers.ModelSerializer):
    item_count = serializers.IntegerField(read_only=True, required=False)
    slug = serializers.SlugField(required=False, allow_blank=True, max_length=160)

    class Meta:
        model = PolicyType
        fields = (
            'public_id',
            'name',
            'slug',
            'description',
            'sort_order',
            'is_active',
            'item_count',
            'created_at',
            'updated_at',
        )
        read_only_fields = (
            'public_id',
            'item_count',
            'created_at',
            'updated_at',
        )

    def validate_name(self, value):
        name = (value or '').strip()
        if not name:
            raise serializers.ValidationError('Name is required.')
        qs = PolicyType.objects.filter(name__iexact=name)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                'A Policy Type with this name already exists.'
            )
        return name

    def validate_slug(self, value):
        slug = (value or '').strip().lower()
        if not slug:
            return slug
        qs = PolicyType.objects.filter(slug=slug)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                'A Policy Type with this slug already exists.'
            )
        return slug

    def validate(self, attrs):
        name = attrs.get('name')
        if name is None and self.instance is not None:
            name = self.instance.name
        slug = attrs.get('slug', serializers.empty)
        if slug is serializers.empty:
            if self.instance is None:
                attrs['slug'] = slugify(name or '') or ''
            # On update, omit slug → leave unchanged.
        elif not slug:
            attrs['slug'] = slugify(name or '') or ''

        final_slug = attrs.get('slug')
        if final_slug is None and self.instance is not None:
            final_slug = self.instance.slug
        if final_slug:
            qs = PolicyType.objects.filter(slug=final_slug)
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {'slug': 'A Policy Type with this slug already exists.'}
                )
        elif self.instance is None:
            raise serializers.ValidationError(
                {'slug': 'Slug is required.'}
            )
        return attrs

    def create(self, validated_data):
        instance = PolicyType(**validated_data)
        try:
            instance.full_clean()
        except DjangoValidationError as exc:
            _raise_drf(exc)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        try:
            instance.full_clean()
        except DjangoValidationError as exc:
            _raise_drf(exc)
        instance.save()
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if 'item_count' not in data or data['item_count'] is None:
            data['item_count'] = instance.items.count()
        return data


class PolicyItemAdminSerializer(serializers.ModelSerializer):
    type_public_id = serializers.UUIDField(write_only=True)
    created_by = serializers.SerializerMethodField()
    updated_by = serializers.SerializerMethodField()

    class Meta:
        model = PolicyItem
        fields = (
            'public_id',
            'type_public_id',
            'title',
            'content',
            'is_published',
            'sort_order',
            'published_at',
            'created_by',
            'updated_by',
            'created_at',
            'updated_at',
        )
        read_only_fields = (
            'public_id',
            'published_at',
            'created_by',
            'updated_by',
            'created_at',
            'updated_at',
        )

    def get_created_by(self, obj):
        return _user_public_label(obj.created_by)

    def get_updated_by(self, obj):
        return _user_public_label(obj.updated_by)

    def validate_type_public_id(self, value):
        try:
            return PolicyType.objects.get(public_id=value)
        except PolicyType.DoesNotExist as exc:
            raise serializers.ValidationError('Policy Type not found.') from exc

    def validate_title(self, value):
        title = (value or '').strip()
        if not title:
            raise serializers.ValidationError('Title is required.')
        return title

    def validate_content(self, value):
        cleaned = sanitize_policy_content(value or '')
        if not visible_text(cleaned):
            raise serializers.ValidationError(
                'Content is required and must contain visible text.'
            )
        return cleaned

    def create(self, validated_data):
        policy_type = validated_data.pop('type_public_id')
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        instance = PolicyItem(type=policy_type, **validated_data)
        apply_publish_state(instance)
        if user is not None and getattr(user, 'is_authenticated', False):
            instance.created_by = user
            instance.updated_by = user
        try:
            instance.full_clean()
        except DjangoValidationError as exc:
            _raise_drf(exc)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        if 'type_public_id' in validated_data:
            instance.type = validated_data.pop('type_public_id')
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        apply_publish_state(instance)
        request = self.context.get('request')
        user = getattr(request, 'user', None) if request else None
        if user is not None and getattr(user, 'is_authenticated', False):
            instance.updated_by = user
        try:
            instance.full_clean()
        except DjangoValidationError as exc:
            _raise_drf(exc)
        instance.save()
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['type_public_id'] = str(instance.type.public_id)
        return data


class PublicPolicyItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PolicyItem
        fields = (
            'public_id',
            'title',
            'content',
            'sort_order',
        )
        read_only_fields = fields


class PublicPolicyTypeSerializer(serializers.ModelSerializer):
    items = PublicPolicyItemSerializer(many=True, read_only=True)

    class Meta:
        model = PolicyType
        fields = (
            'public_id',
            'name',
            'slug',
            'sort_order',
            'items',
        )
        read_only_fields = fields
