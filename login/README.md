# Login

A sign-in card rendering a Symfony login form through the form theme, with the last authentication error.

```twig {"preview":true}
<div class="w-full max-w-sm">
    <twig:LoginForm :form="form" forgotPasswordHref="#" signupHref="#" />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://minspec.github.io/uxor/?recipe=login#recipes). To install `login` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

`templates/components/LoginForm.html.twig` selects the [form theme](../form-theme/README.md) locally with `{% form_theme form 'form/uxor_layout.html.twig' %}`. You can use the block without setting `twig.form_themes`.

The form posts back to the login page, which the `security.yaml` below sets as the firewall's `check_path`: Symfony's `form_login` authenticator reads it there. So the fields keep the names `form_login` expects: `_username`, `_password`, `_remember_me`, and a `_csrf_token` checked against the `authenticate` token id.

```php
// src/Form/LoginType.php
final class LoginType extends AbstractType
{
    public function buildForm(FormBuilderInterface $builder, array $options): void
    {
        $builder
            ->add('_username', EmailType::class, ['label' => 'Email', 'attr' => ['autocomplete' => 'email']])
            ->add('_password', PasswordType::class, ['label' => 'Password', 'attr' => ['autocomplete' => 'current-password']])
            ->add('_remember_me', CheckboxType::class, ['label' => 'Remember me', 'required' => false]);
    }

    public function configureOptions(OptionsResolver $resolver): void
    {
        $resolver->setDefaults(['csrf_field_name' => '_csrf_token', 'csrf_token_id' => 'authenticate']);
    }

    public function getBlockPrefix(): string
    {
        return ''; // _username, not login[_username]
    }
}
```

`_remember_me` only works when the firewall has a `remember_me` section, and the `security.yaml` below has none: add one, or drop the field. `LoginForm` shows the checkbox only when the form has it.

```php
// src/Controller/SecurityController.php
#[Route('/login', name: 'app_login')]
public function login(AuthenticationUtils $authenticationUtils): Response
{
    $form = $this->createForm(LoginType::class, ['_username' => $authenticationUtils->getLastUsername()]);

    return $this->render('security/login.html.twig', [
        'form' => $form,
        'error' => $authenticationUtils->getLastAuthenticationError(),
    ]);
}
```

```yaml
# config/packages/security.yaml
security:
    firewalls:
        main:
            form_login:
                login_path: app_login
                check_path: app_login
                enable_csrf: true
```

The page below extends the `layouts` recipe's `auth.html.twig` (`ux:install layouts`); extend your own base template otherwise.

```twig
{# templates/security/login.html.twig #}
{% extends 'layouts/auth.html.twig' %}

{% block title %}Sign in{% endblock %}
{% block content %}
    <twig:LoginForm :form="form" :error="error" forgotPasswordHref="{{ path('app_forgot_password') }}" signupHref="{{ path('app_register') }}" />
{% endblock %}
```

`forgotPasswordHref` and `signupHref` are optional: without one, its link is left out. The routes above are those of the `forgot-password` and `signup` READMEs.

### Sign in with a username

If your user provider looks up accounts by username, use `TextType` for the `_username` field in `LoginType`. Keep the empty block prefix and the `_password` field with `autocomplete="current-password"`.

```php
$builder->add('_username', TextType::class, [
    'label' => 'Username',
    'attr' => ['autocomplete' => 'username'],
]);
```

People see the label “Username” and enter their account identifier. `LoginForm` renders the fields named `_username` and `_password`, which match the default `form_login` parameters. If you change `username_parameter` or `password_parameter`, update the field names in the form type, controller and copied block together. See [signup](../signup/README.md#register-with-a-username) for the matching registration form.

### Show and hide the password

For an optional reveal button, install [`password-input`](../password-input/README.md). Add `'block_prefix' => 'reveal_password'` to the `PasswordType` options and add this widget to your copy of `templates/form/uxor_layout.html.twig`.

```twig
{% block reveal_password_widget %}
    {% set _control = 'PasswordInput' %}
    {{ block('uxor_control') }}
{% endblock %}
```

The [form theme](../form-theme/README.md) still renders the row. Its `uxor_control` block passes the field ID, full name and attributes to `PasswordInput`, including `autocomplete`, `aria-describedby` for help and errors, and `aria-invalid` on invalid fields. Leave the password value empty when rendering the form again.

## API Reference

::: api-reference
