<?php

namespace App\Command;

use Symfony\Component\Console\Attribute\AsCommand;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\ArrayInput;
use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Input\InputOption;
use Symfony\Component\Console\Output\OutputInterface;

#[AsCommand('app:build-styles', description: 'Build the Toolkit fixture stylesheet')]
final class BuildStylesCommand extends Command
{
    protected function configure(): void
    {
        $this->addOption('minify', null, InputOption::VALUE_NONE, 'Minify the compiled CSS');
    }

    protected function execute(InputInterface $input, OutputInterface $output): int
    {
        return $this->getApplication()->find('tailwind:build')->run(new ArrayInput([
            'input_css' => 'assets/styles/toolkit-fixtures.css',
            '--minify' => $input->getOption('minify'),
        ]), $output);
    }
}
