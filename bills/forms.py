import json

from django import forms


class IntakeForm(forms.Form):
    receipt = forms.FileField(
        label="Receipt (.txt)",
        widget=forms.ClearableFileInput(attrs={"accept": ".txt,text/plain"}),
    )
    chat = forms.CharField(
        label="Group chat",
        max_length=10_000,
        widget=forms.Textarea(attrs={"rows": 7, "placeholder": "Ana: I paid €24. Luis: I had the pasta."}),
    )

    def clean_receipt(self):
        receipt = self.cleaned_data["receipt"]
        if not receipt.name.lower().endswith(".txt") or receipt.size > 20_000:
            raise forms.ValidationError("Upload a .txt receipt up to 20 KB.")
        try:
            text = receipt.read().decode("utf-8-sig").strip()
        except UnicodeDecodeError as exc:
            raise forms.ValidationError("Use a UTF-8 text file.") from exc
        if not text:
            raise forms.ValidationError("The receipt is empty.")
        return text


class DraftField(forms.JSONField):
    def prepare_value(self, value):
        if isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False, indent=2)
        return super().prepare_value(value)


class ReviewForm(forms.Form):
    details = DraftField(
        label="Editable draft",
        widget=forms.Textarea(attrs={"rows": 21, "spellcheck": "false", "class": "json-editor"}),
    )
