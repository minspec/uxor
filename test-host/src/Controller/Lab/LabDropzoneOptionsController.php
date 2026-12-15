<?php

declare(strict_types=1);

namespace App\Controller\Lab;

use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\File\UploadedFile;
use Symfony\Component\HttpFoundation\Request;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;
use Symfony\Component\Validator\Constraints as Assert;
use Symfony\UX\Dropzone\Form\DropzoneType;
use Symfony\UX\Turbo\TurboBundle;

/**
 * Dropzone options lab scenario under /lab/dropzone-options.
 */
#[Route('/lab', options: ['uxor_security' => 'development-only'])]
final class LabDropzoneOptionsController extends AbstractController
{
    #[Route('/dropzone-options/{page}', name: 'app_lab_dropzone_options', requirements: ['page' => 'one|two'], defaults: ['page' => 'one'], methods: ['GET', 'POST'])]
    public function dropzoneOptions(Request $request, string $page): Response
    {
        if ($request->isMethod('POST') && \in_array($request->request->get('action'), ['replace', 'update'], true)) {
            $request->setRequestFormat(TurboBundle::STREAM_FORMAT);

            return $this->render('lab/dropzone_options.stream.html.twig', ['action' => $request->request->get('action')]);
        }

        $upload = null;
        if ('1' === $request->query->getString('form')) {
            $upload = $this->createFormBuilder(null, ['action' => $this->generateUrl('app_lab_dropzone_options', ['page' => $page, 'form' => 1])])
                ->add('document', DropzoneType::class, ['constraints' => [new Assert\NotNull(message: 'Choose a document.')]])
                ->getForm();
            $upload->handleRequest($request);
            if ($upload->isSubmitted() && $upload->isValid() && ($document = $upload->get('document')->getData()) instanceof UploadedFile) {
                return $this->redirectToRoute('app_lab_dropzone_options', ['page' => $page, 'form' => 1, 'posted' => $document->getClientOriginalName()], Response::HTTP_SEE_OTHER);
            }
        }

        $quiet = null;
        if ('quiet' === $request->query->getString('form')) {
            $quiet = $this->createFormBuilder(null, ['action' => $this->generateUrl('app_lab_dropzone_options', ['page' => $page, 'form' => 'quiet'])])
                ->add('quiet', DropzoneType::class, ['placeholder' => false, 'required' => false, 'help' => 'PNG or JPG, up to 1 MB.'])
                ->add('plain', DropzoneType::class, ['required' => false, 'attr' => ['accept' => 'image/png,image/jpeg'], 'help' => 'PNG or JPG.'])
                ->getForm();
        }

        return $this->render('lab/dropzone_options.html.twig', [
            'page' => $page,
            'upload' => $upload?->createView(),
            'quiet' => $quiet?->createView(),
            'posted' => $request->query->getString('posted'),
            'description' => LabScenarios::ALL['dropzone-options'],
        ], new Response(null, $upload?->isSubmitted() ? 422 : 200));
    }
}
