<?php

declare(strict_types=1);

namespace App\Controller\Lab;

use App\Form\AutocompleteFixtureType;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

/**
 * Form Back and Autocomplete form lab scenarios under /lab/*.
 */
#[Route('/lab', options: ['uxor_security' => 'development-only'])]
final class LabFormsController extends AbstractController
{
    #[Route('/form-back/{method}', name: 'app_lab_form_back', requirements: ['method' => 'get|post'], defaults: ['method' => 'get'], methods: ['GET', 'POST'])]
    public function formBack(Request $request, string $method): Response
    {
        $fields = ['name', 'fruit', 'due'];
        if ($request->isMethod('POST')) {
            $sent = array_map(static fn (string $field): string => $request->request->getString($field), array_combine($fields, $fields));

            return $this->redirectToRoute('app_lab_form_back', ['method' => $method, ...array_filter($sent)], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/form_back.html.twig', [
            'method' => $method,
            'page' => 'two' === $request->query->getString('page') ? 'two' : 'one',
            'values' => array_map(static fn (string $field): string => $request->query->getString($field), array_combine($fields, $fields)),
            'description' => LabScenarios::ALL['form-back'],
        ]);
    }

    #[Route('/autocomplete', name: 'app_lab_autocomplete', methods: ['GET', 'POST'])]
    public function autocomplete(Request $request): Response
    {
        $form = $this->createForm(
            AutocompleteFixtureType::class,
            $request->query->getBoolean('defaults') ? ['country' => 'FR', 'languages' => ['en', 'fr']] : null,
        );
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            $country = $form->get('country')->getData();
            $rawLanguages = $form->get('languages')->getData();
            $languages = \is_array($rawLanguages) ? array_values(array_filter($rawLanguages, 'is_string')) : [];
            $customer = $form->get('customer')->getData();

            return $this->redirectToRoute('app_lab_autocomplete', [
                'submitted' => \sprintf(
                    '%s; %s; %s',
                    \is_string($country) ? $country : '',
                    implode(',', $languages),
                    \is_string($customer) ? $customer : '-',
                ),
            ], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/autocomplete.html.twig', [
            'form' => $form,
            'submitted' => $request->query->getString('submitted'),
            'clear' => '1' === $request->query->getString('clear'),
            'form_reset' => !$request->query->getBoolean('bare'),
            'description' => LabScenarios::ALL['autocomplete'],
        ], new Response(null, $form->isSubmitted() ? 422 : 200));
    }
}
