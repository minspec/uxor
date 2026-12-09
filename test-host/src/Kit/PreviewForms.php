<?php

namespace App\Kit;

use App\DataTable\OrdersTable;
use App\Form\ChangePasswordType;
use App\Form\ForgotPasswordType;
use App\Form\LoginType;
use App\Form\ProfileType;
use App\Form\RegistrationType;
use App\Form\ResetPasswordType;
use App\Form\ResourceFormType;
use Symfony\Component\Form\FormFactoryInterface;
use Symfony\Component\Form\FormTypeInterface;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\RequestStack;

/**
 * The variables a README example can use: blocks taking a Symfony form get one as `form`, the data table's examples
 * the test host's orders as `table`, read from the current request like an app's controller would.
 */
final class PreviewForms
{
    private const FORMS = [
        'login' => LoginType::class,
        'signup' => RegistrationType::class,
        'forgot-password' => ForgotPasswordType::class,
        'reset-password' => ResetPasswordType::class,
        'settings-profile' => ProfileType::class,
        'settings-password' => ChangePasswordType::class,
        'form-page' => ResourceFormType::class,
    ];

    /**
     * Maps each form-block recipe name to its Twig component name, Symfony FormType class, whether it delegates
     * root error rendering to `form_widget(form)` (`LoginForm` renders individual `form_row()`s and uses `error`),
     * and any required extra props.
     *
     * @return array<string, array{component: string, formType: class-string<FormTypeInterface<mixed>>, rootErrors: bool, props?: string}>
     */
    public static function formBlocks(): array
    {
        return [
            'login' => ['component' => 'LoginForm', 'formType' => LoginType::class, 'rootErrors' => false],
            'signup' => ['component' => 'SignupForm', 'formType' => RegistrationType::class, 'rootErrors' => true],
            'forgot-password' => ['component' => 'ForgotPasswordForm', 'formType' => ForgotPasswordType::class, 'rootErrors' => true],
            'reset-password' => ['component' => 'ResetPasswordForm', 'formType' => ResetPasswordType::class, 'rootErrors' => true],
            'settings-profile' => ['component' => 'SettingsProfile', 'formType' => ProfileType::class, 'rootErrors' => true, 'props' => 'name="Bonnie Green" email="bonnie@example.com"'],
            'settings-password' => ['component' => 'SettingsPassword', 'formType' => ChangePasswordType::class, 'rootErrors' => true],
            'form-page' => ['component' => 'FormPage', 'formType' => ResourceFormType::class, 'rootErrors' => true, 'props' => 'title="Edit project"'],
        ];
    }

    public function __construct(
        private readonly FormFactoryInterface $formFactory,
        private readonly OrdersTable $orders,
        private readonly RequestStack $requestStack,
    ) {
    }

    /**
     * @return array<string, mixed>
     */
    public function contextFor(string $recipe): array
    {
        if ('data-table' === $recipe) {
            return ['table' => $this->orders->handleRequest($this->requestStack->getCurrentRequest() ?? new Request())];
        }
        if (!isset(self::FORMS[$recipe])) {
            return [];
        }
        $data = match ($recipe) {
            'settings-profile' => ['name' => 'Bonnie Green', 'email' => 'bonnie@example.com'],
            'form-page' => ['name' => 'Atlas API', 'visibility' => 'private', 'description' => 'Core customer billing and webhook service.', 'notifications' => true],
            default => null,
        };

        return ['form' => $this->formFactory->create(self::FORMS[$recipe], $data, ['csrf_protection' => false])->createView()];
    }
}
