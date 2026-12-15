# Benchmark fixture sources

- Bootstrap examples are from the [5.3.9 official release archive](https://github.com/twbs/bootstrap/releases/download/v5.3.9/bootstrap-5.3.9-examples.zip). The selected pages are Album, Blog, Checkout, Cover, Pricing, and Product.
- Bulma Templates are from [commit 188672e](https://github.com/BulmaTemplates/bulma-templates/tree/188672e66bccc5e2e946440ebc6214d600860969). The selected pages are Admin, Cover, Forum, Landing, Contact, and Register.
- Pico examples are from [commit b168207](https://github.com/picocss/examples/tree/b16820790d80d95d0dea55415cf72b75da9cfde1). The selected pages are v1 Company, v1 Sign In, v1 Basic Template, v1 Preview, v2 Conditional Styling, and v2 HTML Classless.

The collection license files are in the corresponding directories. Asset origins are listed in `asset-sources.json`. The local copies rewrite third-party stylesheets, scripts, fonts, and static image URLs to local URLs. The Bulma Cover random remote image was replaced with a gray placeholder of the same dimensions. The Bulma Landing random remote background image was removed. The Register remote icon kit was omitted. The same local snapshot is used for both the clean and modified measurements.

Font Awesome 4.7 CSS uses the MIT License and the icon font uses SIL OFL 1.1 under the [Font Awesome license](https://fontawesome.com/v4/license/). The font files retain their embedded license metadata. The local Pico image assets retain the credits and photography links from the source examples.
