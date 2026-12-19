from django import forms
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Genre, Media, Room, Title, Vote


class FormatForm(forms.Form):
    kind = forms.ChoiceField(choices=Media, required=False, widget=forms.HiddenInput)


class CatalogForm(FormatForm):
    q = forms.CharField(
        label="Название",
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": "Поиск по названию"}),
    )


class JoinForm(forms.Form):
    name = forms.CharField(
        max_length=32,
        label="Ваше имя",
        widget=forms.TextInput(
            attrs={"placeholder": "Как к вам обращаться?", "autocomplete": "nickname"}
        ),
    )


class RoomForm(JoinForm):
    mode = forms.ChoiceField(
        choices=Room.Mode, widget=forms.RadioSelect, initial=Room.Mode.SOLO
    )
    media_type = forms.ChoiceField(
        choices=Media, widget=forms.RadioSelect, initial=Media.MOVIE
    )
    genres = forms.ModelMultipleChoiceField(
        queryset=Genre.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )
    rating = forms.FloatField(
        min_value=0,
        max_value=10,
        required=False,
        widget=forms.NumberInput(attrs={"step": "0.1", "placeholder": "Любой"}),
    )
    minutes = forms.IntegerField(
        min_value=1,
        max_value=600,
        required=False,
        widget=forms.NumberInput(attrs={"placeholder": "Без лимита"}),
    )
    size = forms.TypedChoiceField(
        choices=[(5, "5"), (10, "10"), (20, "20")],
        coerce=int,
        initial=10,
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, mode=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].required = False
        self.default_mode = mode
        if mode:
            self.fields["mode"].initial = mode
            self.fields["mode"].required = False
        self.fields["genres"].queryset = Genre.objects.filter(
            titles__in=Title.listed.all()
        ).distinct()

    def clean_mode(self):
        return self.cleaned_data["mode"] or self.default_mode

    def clean(self):
        data = super().clean()
        if data.get("mode") == Room.Mode.SOLO:
            data.pop("name", None)
        elif not data.get("name") and "name" not in self.errors:
            self.add_error("name", "Укажите имя для комнаты.")
        if any(g.media_type != data.get("media_type") for g in data.get("genres", [])):
            self.add_error("genres", "Жанр не подходит к выбранному формату.")
        return data


class WatchedForm(forms.Form):
    action = forms.ChoiceField(choices=[("add", "Уже смотрел"), ("remove", "Снять отметку")])
    back = forms.CharField(max_length=2048, required=False)

    def clean_back(self):
        path = self.cleaned_data["back"]
        if path.startswith("/") and url_has_allowed_host_and_scheme(
            path, allowed_hosts=set()
        ):
            return path
        return ""


class CardForm(forms.Form):
    card = forms.IntegerField(min_value=1, max_value=2**63 - 1)


class VoteForm(CardForm):
    value = forms.TypedChoiceField(choices=Vote.Choice, coerce=int)


class RemoveMemberForm(forms.Form):
    participant = forms.IntegerField(min_value=1, max_value=2**63 - 1)


class ResultForm(forms.Form):
    mode = forms.ChoiceField(choices=Room.Result)


class LaunchForm(forms.Form):
    init_data = forms.CharField(max_length=8192, widget=forms.HiddenInput)

    def clean_init_data(self):
        from .services.telegram import verify_launch

        return verify_launch(self.cleaned_data["init_data"])
