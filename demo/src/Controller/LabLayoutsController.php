<?php

namespace App\Controller;

use App\Form\ForgotPasswordType;
use App\Form\LoginType;
use App\Form\ProfileType;
use App\Form\RegistrationType;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\EventDispatcher\Attribute\AsEventListener;
use Symfony\Component\Form\Extension\Core\Type\CheckboxType;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;
use Symfony\Component\Security\Http\Authentication\AuthenticationUtils;
use Symfony\Component\Security\Http\Event\LogoutEvent;

/**
 * The layout fixture: each page layout of the kit (`layouts/*.html.twig`) as a full page, holding the blocks and
 * server flows its tests need, exercised by tests/e2e/lab.layouts.spec.ts. The firewall's form login and logout
 * (config/packages/security.yaml) sign the in-memory user in and out here.
 */
#[Route('/lab/layouts', options: ['uxor_security' => 'development-only'])]
final class LabLayoutsController extends AbstractController
{
    #[Route('/app', name: 'app_lab_layouts_app', methods: ['GET'])]
    public function app(): Response
    {
        return $this->render('lab/layouts/app.html.twig');
    }

    #[Route('/app/two', name: 'app_lab_layouts_app_two', methods: ['GET'])]
    public function appTwo(): Response
    {
        return $this->render('lab/layouts/app_two.html.twig');
    }

    #[Route('/settings/profile', name: 'app_lab_layouts_settings_profile', methods: ['GET', 'POST'], options: ['uxor_csrf' => 'symfony-form'])]
    public function settingsProfile(Request $request): Response
    {
        $form = $this->createForm(ProfileType::class, ['name' => 'Bonnie Green', 'email' => 'bonnie@example.com']);
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            $this->addFlash('success', 'Profile saved.');

            return $this->redirectToRoute('app_lab_layouts_settings_profile', [], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/layouts/settings_profile.html.twig', ['form' => $form], new Response(null, $form->isSubmitted() ? 422 : 200));
    }

    /**
     * A section other than the first that saves: its form posts through Turbo (303) and comes back to this section.
     */
    #[Route('/settings/two', name: 'app_lab_layouts_settings_two', methods: ['GET', 'POST'], options: ['uxor_csrf' => 'symfony-form'])]
    public function settingsTwo(Request $request): Response
    {
        $form = $this->createFormBuilder()
            ->add('option', CheckboxType::class, ['label' => 'Option', 'required' => false])
            ->getForm();
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            $this->addFlash('success', 'Preferences saved.');

            return $this->redirectToRoute('app_lab_layouts_settings_two', [], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/layouts/settings_section.html.twig', ['section' => 'Second section', 'form' => $form], new Response(null, $form->isSubmitted() ? 422 : 200));
    }

    #[Route('/settings/three', name: 'app_lab_layouts_settings_three', methods: ['GET'])]
    public function settingsThree(): Response
    {
        return $this->render('lab/layouts/settings_section.html.twig', ['section' => 'Third section', 'form' => null]);
    }

    #[Route('/auth/login', name: 'app_lab_layouts_login', methods: ['GET', 'POST'], options: ['uxor_csrf' => 'firewall-form'])]
    public function login(AuthenticationUtils $authenticationUtils): Response
    {
        $form = $this->createForm(LoginType::class, ['_username' => $authenticationUtils->getLastUsername()]);

        return $this->render('lab/layouts/login.html.twig', ['form' => $form, 'error' => $authenticationUtils->getLastAuthenticationError()]);
    }

    #[Route('/logout', name: 'app_lab_layouts_logout', methods: ['POST'], options: ['uxor_csrf' => 'firewall-logout'])]
    public function logout(): never
    {
        throw new \LogicException('The firewall handles the logout.');
    }

    /**
     * A flash message for the login page (the auth layout), after the firewall has invalidated the session.
     */
    #[AsEventListener(event: LogoutEvent::class, dispatcher: 'security.event_dispatcher.lab_layouts', priority: -100)]
    public function onLogout(LogoutEvent $event): void
    {
        $event->getRequest()->getSession()->getFlashBag()->add('info', 'You are signed out.');
    }

    #[Route('/auth/signup', name: 'app_lab_layouts_signup', methods: ['GET', 'POST'], options: ['uxor_csrf' => 'symfony-form'])]
    public function signup(Request $request): Response
    {
        $form = $this->createForm(RegistrationType::class);
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            $this->addFlash('success', 'Welcome aboard!');

            return $this->redirectToRoute('app_lab_layouts_app', [], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/layouts/signup.html.twig', ['form' => $form], new Response(null, $form->isSubmitted() ? 422 : 200));
    }

    #[Route('/auth/forgot-password', name: 'app_lab_layouts_forgot_password', methods: ['GET', 'POST'], options: ['uxor_csrf' => 'symfony-form'])]
    public function forgotPassword(Request $request): Response
    {
        $form = $this->createForm(ForgotPasswordType::class);
        $form->handleRequest($request);
        if ($form->isSubmitted() && $form->isValid()) {
            // Turbo needs a redirect after a successful submit
            return $this->redirectToRoute('app_lab_layouts_forgot_password', ['sent' => 1], Response::HTTP_SEE_OTHER);
        }

        return $this->render('lab/layouts/forgot_password.html.twig', ['form' => $form, 'sent' => $request->query->getBoolean('sent')], new Response(null, $form->isSubmitted() ? 422 : 200));
    }

    #[Route('/blank', name: 'app_lab_layouts_blank', methods: ['GET'])]
    public function blank(): Response
    {
        return $this->render('lab/layouts/blank.html.twig');
    }

    #[Route('/error', name: 'app_lab_layouts_error', methods: ['GET'])]
    public function error(): Response
    {
        return $this->render('lab/layouts/error.html.twig', [], new Response(null, Response::HTTP_NOT_FOUND));
    }
}
