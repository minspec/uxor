# Signup

A registration card rendering a Symfony form through the form theme.

```twig {"preview":true}
<div class="w-full max-w-sm">
    <twig:SignupForm :form="form" loginHref="#" />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://minspec.github.io/uxor/?recipe=signup#recipes). To install `signup` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

`SignupForm` renders every field of the form in order. Its template, `templates/components/SignupForm.html.twig`, selects the [form theme](../form-theme/README.md) locally with `{% form_theme form 'form/uxor_layout.html.twig' %}`. You can use the block without setting `twig.form_themes`.

```php
// src/Form/RegistrationType.php
final class RegistrationType extends AbstractType
{
    public function buildForm(FormBuilderInterface $builder, array $options): void
    {
        $builder
            ->add('name', TextType::class, ['constraints' => [new NotBlank()]])
            ->add('email', EmailType::class, ['constraints' => [new NotBlank(), new Email()]])
            ->add('plainPassword', PasswordType::class, ['label' => 'Password', 'help' => 'At least 12 characters.', 'constraints' => [new NotBlank(), new Length(min: 12)]])
            ->add('terms', CheckboxType::class, ['label' => 'I accept the terms', 'mapped' => false, 'constraints' => [new IsTrue()]]);
    }
}
```

```php
// src/Controller/RegistrationController.php
#[Route('/register', name: 'app_register')]
public function register(Request $request): Response
{
    $form = $this->createForm(RegistrationType::class);
    $form->handleRequest($request);

    if ($form->isSubmitted() && $form->isValid()) {
        // ... hash the password, persist the user, log them in
        return $this->redirectToRoute('app_home', [], Response::HTTP_SEE_OTHER);
    }

    // 422 lets Turbo render the errors
    return $this->render('registration/register.html.twig', ['form' => $form], new Response(null, $form->isSubmitted() ? 422 : 200));
}
```

The page below extends the `layouts` recipe's `auth.html.twig` (`ux:install layouts`); extend your own base template otherwise.

```twig
{# templates/registration/register.html.twig #}
{% extends 'layouts/auth.html.twig' %}

{% block title %}Create an account{% endblock %}
{% block content %}
    <twig:SignupForm :form="form" loginHref="{{ path('app_login') }}" />
{% endblock %}
```

### Register with a username

For an account identified by username, replace the fields in `RegistrationType::buildForm()` with these two. Keep the same `SignupForm` and controller.

```php
$builder
    ->add('username', TextType::class, [
        'label' => 'Username',
        'attr' => ['autocomplete' => 'username'],
        'constraints' => [new NotBlank()],
    ])
    ->add('plainPassword', PasswordType::class, [
        'label' => 'Password',
        'attr' => ['autocomplete' => 'new-password'],
        'help' => 'At least 12 characters.',
        'constraints' => [new NotBlank(), new Length(min: 12)],
    ]);
```

Symfony trims the username before `NotBlank` checks it. Your application decides how to store it and enforce uniqueness. The [login form](../login/README.md#sign-in-with-a-username) submits that same identifier under the firewall's default `_username` parameter.

For a [password reveal button](../login/README.md#show-and-hide-the-password), use the same custom widget with `new-password` here so the [form theme](../form-theme/README.md) keeps the help and errors linked to the field.

If the new account opens a dashboard with no repositories yet, use [`EmptyState`](../empty-state/README.md) to offer a first action such as creating a repository.

## API Reference

::: api-reference
