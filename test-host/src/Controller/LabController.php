<?php

namespace App\Controller;

use App\Controller\Lab\LabScenarios;
use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;
use Symfony\UX\Turbo\TurboBundle;

/**
 * Turbo / Live Component scenario pages (one route per scenario under /lab/), each exercised by
 * tests/e2e/lab.*.spec.ts.
 */
#[Route('/lab', options: ['uxor_security' => 'development-only'])]
final class LabController extends AbstractController
{
    #[Route('', name: 'app_lab')]
    public function index(): Response
    {
        return $this->render('lab/index.html.twig', ['scenarios' => LabScenarios::ALL]);
    }

    #[Route('/live-modal', name: 'app_lab_live_modal')]
    #[Route('/live-table', name: 'app_lab_live_table')]
    #[Route('/live-drawer', name: 'app_lab_live_drawer')]
    #[Route('/live-form', name: 'app_lab_live_form')]
    #[Route('/live-date-picker', name: 'app_lab_live_date_picker')]
    #[Route('/live-calendar', name: 'app_lab_live_calendar')]
    #[Route('/live-autocomplete', name: 'app_lab_live_autocomplete')]
    #[Route('/live-chart', name: 'app_lab_live_chart')]
    #[Route('/live-dropzone', name: 'app_lab_live_dropzone')]
    #[Route('/live-editor', name: 'app_lab_live_editor')]
    #[Route('/live-values', name: 'app_lab_live_values')]
    #[Route('/live-primitives', name: 'app_lab_live_primitives')]
    public function live(Request $request, string $_route): Response
    {
        $name = str_replace('_', '-', substr($_route, \strlen('app_lab_')));
        $props = [];
        if ('live-values' === $name) {
            $only = $request->query->getString('only');
            if (1 === preg_match('/^[a-z-]{1,20}$/', $only)) {
                $props['only'] = $only;
            }
        }

        return $this->render('lab/live.html.twig', [
            'name' => $name,
            'description' => LabScenarios::ALL[$name],
            'component' => 'Lab:'.str_replace(' ', '', ucwords(str_replace('-', ' ', $name))),
            'props' => $props,
        ]);
    }

    #[Route('/turbo-nav/{page}', name: 'app_lab_turbo_nav', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function turboNav(string $page): Response
    {
        return $this->render('lab/turbo_nav.html.twig', [
            'page' => $page,
            'description' => LabScenarios::ALL['turbo-nav'],
            'scenarios' => array_diff(array_keys(LabScenarios::ALL), ['turbo-nav']),
        ]);
    }

    #[Route('/turbo-restore/{page}', name: 'app_lab_turbo_restore', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function turboRestore(Request $request, string $page): Response
    {
        return $this->render('lab/turbo_restore.html.twig', [
            'page' => $page,
            'step' => $request->query->getInt('step'),
            'description' => LabScenarios::ALL['turbo-restore'],
        ]);
    }

    #[Route('/turbo-nav/save', name: 'app_lab_turbo_nav_save', methods: ['POST'])]
    public function turboNavSave(): Response
    {
        $this->addFlash('success', 'Settings saved.');

        return $this->redirectToRoute('app_lab_turbo_nav', ['page' => 'two'], Response::HTTP_SEE_OTHER);
    }

    #[Route('/turbo-stream-toast', name: 'app_lab_turbo_stream_toast', methods: ['GET', 'POST'])]
    public function turboStreamToast(Request $request): Response
    {
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/turbo_stream_toast.stream.html.twig', [
                'count' => $request->request->getInt('count') + 1,
                'timeout' => max(0, $request->request->getInt('timeout', 5000)),
            ]);
        }

        return $this->render('lab/turbo_stream_toast.html.twig', ['description' => LabScenarios::ALL['turbo-stream-toast']]);
    }

    #[Route('/turbo-frame-detail/{item}', name: 'app_lab_turbo_frame_detail', defaults: ['item' => null])]
    public function turboFrameDetail(?string $item): Response
    {
        if (null !== $item && !isset(LabScenarios::ITEMS[$item])) {
            throw $this->createNotFoundException();
        }

        return $this->render('lab/turbo_frame_detail.html.twig', [
            'items' => LabScenarios::ITEMS,
            'item' => $item,
            'description' => LabScenarios::ALL['turbo-frame-detail'],
        ]);
    }

    #[Route('/permanent-plus-live/{page}', name: 'app_lab_permanent_plus_live', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'])]
    public function permanentPlusLive(string $page): Response
    {
        return $this->render('lab/permanent_plus_live.html.twig', ['page' => $page, 'description' => LabScenarios::ALL['permanent-plus-live']]);
    }

    #[Route('/value-matrix/{page}', name: 'app_lab_value_matrix', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'], methods: ['GET', 'POST'])]
    public function valueMatrix(Request $request, string $page): Response
    {
        $only = $request->isMethod('POST') ? $request->request->getString('only') : $request->query->getString('only');
        $only = 1 === preg_match('/^[a-z-]{1,20}$/', $only) ? $only : '';
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/value_matrix.stream.html.twig', [
                'page' => $page,
                'only' => $only,
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render('lab/value_matrix.html.twig', [
            'page' => $page,
            'only' => $only,
            'load' => $request->query->getInt('load'),
            'description' => LabScenarios::ALL['value-matrix'],
        ]);
    }

    #[Route('/primitives/{page}', name: 'app_lab_primitives', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'], methods: ['GET', 'POST'])]
    public function primitives(Request $request, string $page): Response
    {
        if ($request->isMethod('POST')) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/primitives.stream.html.twig', [
                'action' => 'update' === $request->request->get('action') ? 'update' : 'replace',
            ]);
        }

        return $this->render('lab/primitives.html.twig', [
            'page' => $page,
            'load' => $request->query->getInt('load'),
            'step' => $request->query->getInt('step'),
            'description' => LabScenarios::ALL['primitives'],
        ]);
    }
}
