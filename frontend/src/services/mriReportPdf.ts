import { jsPDF } from 'jspdf';
import autoTable from 'jspdf-autotable';

export interface MriReportData {
  id: string;
  date: string;
  time: string;
  type: string;
  status: string;
  prediction?: string;
  confidence?: string;
  viewType: string;
  verified?: boolean;
  analyzedOn?: string;
  report_preview?: string;
  model_pipeline?: string;
}

export interface MriPdfGenerationResult {
  success: boolean;
  filename: string;
  reportId?: string;
  error?: string;
}

function createReportId(scanId: string): string {
  const timestamp = new Date();
  const datePart = [
    timestamp.getFullYear(),
    String(timestamp.getMonth() + 1).padStart(2, '0'),
    String(timestamp.getDate()).padStart(2, '0')
  ].join('');
  const timePart = [
    String(timestamp.getHours()).padStart(2, '0'),
    String(timestamp.getMinutes()).padStart(2, '0'),
    String(timestamp.getSeconds()).padStart(2, '0')
  ].join('');
  const scanPart = scanId.replace(/[^a-z0-9]/gi, '').slice(-8).toUpperCase() || 'SCAN';
  const randomPart = Math.random().toString(36).slice(2, 8).toUpperCase();
  return `SS-MRI-${datePart}-${timePart}-${scanPart}-${randomPart}`;
}

function addWrappedText(
  doc: jsPDF,
  text: string,
  x: number,
  y: number,
  maxWidth: number,
  lineHeight = 4
): number {
  const lines = doc.splitTextToSize(text || 'Not available', maxWidth) as string[];
  doc.text(lines, x, y);
  return y + lines.length * lineHeight;
}

export function buildMriReportPdfDocument(scan: MriReportData): {
  doc: jsPDF;
  filename: string;
  reportId: string;
} {
  const reportId = createReportId(scan.id);
  const generatedAt = new Date();
  const datePart = generatedAt.toISOString().slice(0, 10);
  const filename = `ScanSaarthi_MRI_Report_${reportId}.pdf`;
  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4', compress: true });

  const pageWidth = 210;
  const pageHeight = 297;
  const margin = 16;
  const contentWidth = pageWidth - margin * 2;
  let y = 18;

  doc.setFillColor(9, 9, 11);
  doc.roundedRect(margin, y, 11, 11, 2, 2, 'F');
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(8);
  doc.setTextColor(255, 255, 255);
  doc.text('SS', margin + 2.2, y + 7.5);

  doc.setTextColor(9, 9, 11);
  doc.setFontSize(17);
  doc.text('ScanSaarthi', margin + 15, y + 7);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(7.5);
  doc.setTextColor(107, 114, 128);
  doc.text('AI-assisted brain health screening platform', margin + 15, y + 11);

  doc.setFont('helvetica', 'bold');
  doc.setFontSize(10);
  doc.setTextColor(9, 9, 11);
  doc.text('MRI ANALYSIS REPORT', pageWidth - margin, y + 5, { align: 'right' });
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(7);
  doc.setTextColor(75, 85, 99);
  doc.text(`Report ID: ${reportId}`, pageWidth - margin, y + 9, { align: 'right' });
  doc.text(`Generated: ${generatedAt.toLocaleString('en-GB')}`, pageWidth - margin, y + 13, { align: 'right' });

  y += 18;
  doc.setDrawColor(9, 9, 11);
  doc.setLineWidth(0.5);
  doc.line(margin, y, pageWidth - margin, y);
  y += 9;

  doc.setFont('helvetica', 'bold');
  doc.setFontSize(10);
  doc.setTextColor(9, 9, 11);
  doc.text('SCAN AND ANALYSIS DETAILS', margin, y);
  y += 4;

  autoTable(doc, {
    startY: y,
    margin: { left: margin, right: margin },
    theme: 'grid',
    body: [
      ['Scan ID', scan.id],
      ['Study type', scan.type || 'Brain MRI'],
      ['Scan date', `${scan.date} ${scan.time}`.trim()],
      ['Analyzed on', scan.analyzedOn || 'Not available'],
      ['View orientation', scan.viewType || 'Not available'],
      ['Assessment status', scan.status || 'Not available'],
      ['MRI verified', scan.verified ? 'Yes' : 'No'],
      ['Model pipeline', scan.model_pipeline || 'Not available']
    ],
    columnStyles: {
      0: { cellWidth: 42, fontStyle: 'bold' },
      1: { cellWidth: contentWidth - 42 }
    },
    styles: { font: 'helvetica', fontSize: 8, cellPadding: 3, textColor: [31, 41, 55] },
    alternateRowStyles: { fillColor: [249, 250, 251] }
  });

  y = ((doc as jsPDF & { lastAutoTable: { finalY: number } }).lastAutoTable.finalY) + 10;
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(10);
  doc.setTextColor(9, 9, 11);
  doc.text('SCREENING RESULT', margin, y);
  y += 4;

  autoTable(doc, {
    startY: y,
    margin: { left: margin, right: margin },
    theme: 'grid',
    head: [['Finding', 'Reported value']],
    body: [
      ['AI prediction', scan.prediction || 'Not available'],
      ['Confidence', scan.confidence || 'Not available'],
      ['MRI validation', scan.verified ? 'Brain MRI verified' : 'Verification unavailable']
    ],
    headStyles: { fillColor: [9, 9, 11], textColor: [255, 255, 255], fontStyle: 'bold' },
    styles: { font: 'helvetica', fontSize: 8, cellPadding: 3, textColor: [31, 41, 55] },
    columnStyles: { 0: { cellWidth: 55, fontStyle: 'bold' }, 1: { cellWidth: contentWidth - 55 } }
  });

  y = ((doc as jsPDF & { lastAutoTable: { finalY: number } }).lastAutoTable.finalY) + 10;
  if (y > pageHeight - 70) {
    doc.addPage();
    y = 20;
  }

  doc.setFont('helvetica', 'bold');
  doc.setFontSize(10);
  doc.setTextColor(9, 9, 11);
  doc.text('REPORT SUMMARY', margin, y);
  y += 5;
  doc.setFillColor(249, 250, 251);
  doc.setDrawColor(229, 231, 235);
  const summary = scan.report_preview || 'No narrative report summary was returned for this scan.';
  const summaryLines = doc.splitTextToSize(summary, contentWidth - 10) as string[];
  const summaryHeight = Math.max(22, summaryLines.length * 4 + 10);
  doc.roundedRect(margin, y, contentWidth, summaryHeight, 2, 2, 'FD');
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(8.5);
  doc.setTextColor(31, 41, 55);
  addWrappedText(doc, summary, margin + 5, y + 7, contentWidth - 10, 4);
  y += summaryHeight + 10;

  if (y > pageHeight - 48) {
    doc.addPage();
    y = 20;
  }
  doc.setFillColor(255, 251, 235);
  doc.setDrawColor(252, 211, 77);
  doc.roundedRect(margin, y, contentWidth, 25, 2, 2, 'FD');
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(8);
  doc.setTextColor(146, 64, 14);
  doc.text('IMPORTANT MEDICAL NOTICE', margin + 4, y + 6);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(7);
  doc.setTextColor(120, 53, 15);
  addWrappedText(
    doc,
    'This report is an AI-assisted screening record and is not a diagnosis. Discuss findings with a qualified healthcare professional before making medical decisions.',
    margin + 4,
    y + 11,
    contentWidth - 8,
    3.8
  );

  const totalPages = doc.getNumberOfPages();
  for (let page = 1; page <= totalPages; page += 1) {
    doc.setPage(page);
    doc.setDrawColor(229, 231, 235);
    doc.setLineWidth(0.2);
    doc.line(margin, pageHeight - 14, pageWidth - margin, pageHeight - 14);
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(6.5);
    doc.setTextColor(107, 114, 128);
    doc.text(`ScanSaarthi MRI Report  •  ${reportId}`, margin, pageHeight - 9);
    doc.text(`Generated ${datePart}  •  Page ${page} of ${totalPages}`, pageWidth - margin, pageHeight - 9, {
      align: 'right'
    });
  }

  return { doc, filename, reportId };
}

export async function downloadMriReportPdf(scan: MriReportData): Promise<MriPdfGenerationResult> {
  if (!scan?.id) {
    return { success: false, filename: '', error: 'MRI scan data is missing.' };
  }

  try {
    const { doc, filename, reportId } = buildMriReportPdfDocument(scan);
    doc.save(filename);
    return { success: true, filename, reportId };
  } catch (error) {
    console.error('Failed to generate MRI report PDF:', error);
    return {
      success: false,
      filename: '',
      error: error instanceof Error ? error.message : 'Unknown PDF generation error'
    };
  }
}
