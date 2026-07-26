# Osobný receptár – čistý inštalačný balík 1.1.1

Tento balík obsahuje iba súbory potrebné na vytvorenie receptára a jeho nasadenie na GitHub Pages.

## Prvé nasadenie vo Windows

1. Rozbaľ celý ZIP do nového priečinka.
2. Dvakrát klikni na `START-INSTALL.cmd`.
3. Prihlásenie prebehne cez oficiálne okno GitHubu v prehliadači.
4. Zadaj názov nového repozitára a receptára.
5. Inštalátor vytvorí verejný repozitár, zapne GitHub Pages a počká na prvé publikovanie.

Nepoužívaj samostatný „dokončovací“ skript. V tomto balíku žiadny nie je.

## Kde sa čo upravuje

- recepty: `content/recipes/*.json`
- vzor receptu: `content/recipe-template.json`
- farby a písma: `site/assets/theme.css`
- karta receptu a generovanie: `scripts/build.py`
- detail receptu: `site/templates/recipe.html`
- domovská stránka: `site/templates/home.html`

## Pridanie z URL alebo Instagramu

Na publikovanom webe otvor `Pridať recept`. GitHub formulár vytvorí koncept JSON súboru priamo v `content/recipes`. Otvor odkaz v komentári, skontroluj recept a zmeň:

```json
"status": "draft"
```

na:

```json
"status": "published"
```

Po uložení GitHub automaticky zostaví a publikuje web.

## Dôležité

GitHub nepoužíva heslo účtu na Git operácie. Inštalátor používa GitHub CLI a bezpečné prihlásenie v prehliadači. Žiadne heslo ani token sa neukladá do projektu.

## Oprava vo verzii 1.1.1

Opravená je interpolácia názvu repozitára v PowerShell 5.1. Predchádzajúca verzia mohla skončiť chybou `The variable '$FullRepository?' cannot be retrieved`.
