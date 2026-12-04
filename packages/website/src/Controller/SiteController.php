<?php

declare(strict_types=1);

namespace App\Controller;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\HttpKernel\Attribute\AsController;
use Symfony\Component\Routing\Attribute\Route;
use Twig\Environment;

#[AsController]
final readonly class SiteController
{
    public function __construct(private Environment $twig) {}

    #[Route('/', name: 'site_home', defaults: ['page' => 'home'], methods: ['GET'])]
    #[Route('/about', name: 'site_about', defaults: ['page' => 'about'], methods: ['GET'])]
    #[Route('/help', name: 'site_help', defaults: ['page' => 'help'], methods: ['GET'])]
    #[Route('/contact', name: 'site_contact', defaults: ['page' => 'contact'], methods: ['GET'])]
    public function __invoke(string $page): Response
    {
        return new Response($this->twig->render('site/'.$page.'.html.twig'));
    }
}
