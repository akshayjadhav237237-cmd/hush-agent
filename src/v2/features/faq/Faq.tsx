import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { faqList } from '@/v2/data/adapters';
import { FAQ_SELECTED_IDS } from '@/v2/faqSelection';
import type { FaqItem } from '@/data/types';
import * as Accordion from '@radix-ui/react-accordion';
import { Plus, X } from 'lucide-react';

export const Faq: React.FC = () => {
  const allItems = faqList();
  const items: FaqItem[] = FAQ_SELECTED_IDS
    .map((id) => allItems.find((item) => item.q === id))
    .filter((item): item is FaqItem => item !== undefined);

  return (
    <div className="w-full border-b border-[var(--v2-line)] py-20 sm:py-28">
      <Container>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 items-start">
          {/* Left sticky heading */}
          <div className="lg:col-span-4 lg:sticky lg:top-24">
            <Eyebrow label={COPY_V2.faq.eyebrow} className="mb-4" />
            <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
              {COPY_V2.faq.title.plain}
              <SerifItalic>{COPY_V2.faq.title.italic}</SerifItalic>
            </h2>
            <p className="mt-4 font-body text-sm leading-relaxed text-[var(--v2-muted)]">
              Questions people ask before trusting an agent with a keyboard, browser, or API key.
            </p>
          </div>

          {/* Right Radix Accordion */}
          <div className="lg:col-span-8">
            <Accordion.Root
              type="single"
              collapsible
              className="divide-y divide-[var(--v2-line)] border-y border-[var(--v2-line)]"
            >
              {items.map((item, index) => {
                const numStr = (index + 1).toString().padStart(2, '0');
                const itemValue = `faq-${index}`;

                return (
                  <Accordion.Item key={itemValue} value={itemValue} className="group py-1">
                    <Accordion.Header className="flex">
                      <Accordion.Trigger className="flex w-full items-center justify-between gap-4 py-5 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--v2-accent)] rounded-sm cursor-pointer">
                        <div className="flex items-baseline gap-4 pr-2">
                          <span className="shrink-0 font-mono text-xs text-[var(--v2-muted)] group-data-[state=open]:text-[var(--v2-accent)] transition-colors">
                            {numStr}
                          </span>
                          <span className="font-body text-base sm:text-[17px] font-medium text-[var(--v2-headline)]">
                            {item.q}
                          </span>
                        </div>

                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[var(--v2-line)] text-[var(--v2-muted)] transition-colors group-data-[state=open]:border-[var(--v2-accent)]/40 group-data-[state=open]:bg-[var(--v2-accent-soft)] group-data-[state=open]:text-[var(--v2-accent)]">
                          <Plus className="block h-4 w-4 group-data-[state=open]:hidden" aria-hidden="true" />
                          <X className="hidden h-4 w-4 group-data-[state=open]:block" aria-hidden="true" />
                        </span>
                      </Accordion.Trigger>
                    </Accordion.Header>

                    <Accordion.Content className="pb-6 pl-8 sm:pl-9 pr-4 sm:pr-10 font-body text-sm sm:text-[15px] leading-relaxed text-[var(--v2-muted)]">
                      {item.a}
                    </Accordion.Content>
                  </Accordion.Item>
                );
              })}
            </Accordion.Root>
          </div>
        </div>
      </Container>
    </div>
  );
};

export default Faq;
