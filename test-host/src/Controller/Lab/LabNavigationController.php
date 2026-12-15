<?php

declare(strict_types=1);

namespace App\Controller\Lab;

use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;
use Symfony\UX\Turbo\TurboBundle;

/**
 * Navigation, popover, tooltip, and overlay lab scenarios under /lab/*.
 */
#[Route('/lab', options: ['uxor_security' => 'development-only'])]
final class LabNavigationController extends AbstractController
{
    #[Route('/popover-turbo/{page}', name: 'app_lab_popover_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function popoverTurbo(Request $request, string $page): Response
    {
        return $this->render('lab/popover_turbo.html.twig', [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'step' => $request->query->getInt('step'),
            'open' => $request->query->getBoolean('open'),
            'description' => LabScenarios::ALL['popover-turbo'],
        ]);
    }

    #[Route('/tooltip-turbo/{page}', name: 'app_lab_tooltip_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function tooltipTurbo(Request $request, string $page): Response
    {
        return $this->render('lab/tooltip_turbo.html.twig', [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'step' => $request->query->getInt('step'),
            'description' => LabScenarios::ALL['tooltip-turbo'],
        ]);
    }

    #[Route('/tooltip-stream', name: 'app_lab_tooltip_stream', methods: ['GET', 'POST'])]
    public function tooltipStream(Request $request): Response
    {
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/tooltip_stream.stream.html.twig', [
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render('lab/tooltip_stream.html.twig', ['description' => LabScenarios::ALL['tooltip-stream']]);
    }

    #[Route('/dropdown-turbo/{page}', name: 'app_lab_dropdown_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    #[Route('/modal-turbo/{page}', name: 'app_lab_modal_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    #[Route('/drawer-turbo/{page}', name: 'app_lab_drawer_turbo', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function overlayTurbo(Request $request, string $page, string $_route): Response
    {
        $name = str_replace('_', '-', substr($_route, \strlen('app_lab_')));

        return $this->render(\sprintf('lab/%s.html.twig', str_replace('-', '_', $name)), [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'step' => $request->query->getInt('step'),
            'description' => LabScenarios::ALL[$name],
        ]);
    }

    #[Route('/dropdown-stream', name: 'app_lab_dropdown_stream', methods: ['GET', 'POST'])]
    #[Route('/modal-stream', name: 'app_lab_modal_stream', methods: ['GET', 'POST'])]
    #[Route('/drawer-stream', name: 'app_lab_drawer_stream', methods: ['GET', 'POST'])]
    public function overlayStream(Request $request, string $_route): Response
    {
        $name = str_replace('_', '-', substr($_route, \strlen('app_lab_')));
        $template = str_replace('-', '_', $name);
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render(\sprintf('lab/%s.stream.html.twig', $template), [
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render(\sprintf('lab/%s.html.twig', $template), ['description' => LabScenarios::ALL[$name]]);
    }

    #[Route('/side-nav/{page}', name: 'app_lab_side_nav', requirements: ['page' => 'one|two|three|four'], defaults: ['page' => 'one'])]
    public function sideNav(string $page): Response
    {
        return $this->render('lab/side_nav.html.twig', ['page' => $page, 'description' => LabScenarios::ALL['side-nav']]);
    }

    #[Route('/section-nav/{page}', name: 'app_lab_section_nav', requirements: ['page' => 'profile|account|notifications|billing|security|integrations'], defaults: ['page' => 'profile'])]
    public function sectionNav(string $page): Response
    {
        return $this->render('lab/section_nav.html.twig', ['page' => $page, 'description' => LabScenarios::ALL['section-nav']]);
    }

    #[Route('/mobile-nav/{page}', name: 'app_lab_mobile_nav', requirements: ['page' => 'one|two|three'], defaults: ['page' => 'one'])]
    public function mobileNav(string $page): Response
    {
        return $this->render('lab/mobile_nav.html.twig', ['page' => $page, 'description' => LabScenarios::ALL['mobile-nav']]);
    }

    #[Route('/nav-menu/{page}', name: 'app_lab_nav_menu', requirements: ['page' => 'one|two|three|four'], defaults: ['page' => 'one'])]
    public function navMenu(string $page): Response
    {
        return $this->render('lab/nav_menu.html.twig', ['page' => $page, 'description' => LabScenarios::ALL['nav-menu']]);
    }
}
