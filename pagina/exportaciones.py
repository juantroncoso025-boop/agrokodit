"""Exporta exclusivamente las filas ya filtradas y autorizadas por la vista."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import BytesIO
from math import ceil
from xml.sax.saxutils import escape

from django.http import HttpResponse


def exportar_tabla(titulo, columnas, filas, formato, nombre, filtros=''):
    salida = BytesIO()
    if formato == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        libro = Workbook()
        hoja = libro.active
        hoja.title = 'Reporte'
        hoja.append([titulo])
        hoja.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(columnas))
        hoja['A1'].font = Font(size=16, bold=True, color='173F2C')
        hoja.append([filtros or 'Todos los registros autorizados'])
        hoja.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(columnas))
        hoja['A2'].alignment = Alignment(wrap_text=True, vertical='top')
        hoja.row_dimensions[2].height = 42
        hoja.append(list(columnas))
        for celda in hoja[3]:
            celda.fill = PatternFill('solid', fgColor='173F2C')
            celda.font = Font(color='FFFFFF', bold=True)
            celda.alignment = Alignment(wrap_text=True, vertical='center')
        hoja.row_dimensions[3].height = 32
        for fila in filas:
            hoja.append(list(fila))
            for celda in hoja[hoja.max_row]:
                valor = celda.value
                if isinstance(valor, str):
                    celda.data_type = 's'  # Ningún dato del registro se ejecuta como fórmula.
                elif isinstance(valor, timedelta):
                    celda.number_format = '[h]:mm:ss'
                elif isinstance(valor, (date, datetime)):
                    celda.number_format = 'dd/mm/yyyy'
                elif isinstance(valor, time):
                    celda.number_format = 'hh:mm:ss'
                elif isinstance(valor, (Decimal, float)):
                    celda.number_format = '#,##0.00'
                celda.alignment = Alignment(wrap_text=True, vertical='top')
                if celda.row % 2 == 0:
                    celda.fill = PatternFill('solid', fgColor='EEF5F0')
            lineas = max(ceil(len(str(c.value or '')) / (30 if columnas[c.column - 1] in ('Trabajador', 'Cuadrilla') else 16))
                         for c in hoja[hoja.max_row])
            hoja.row_dimensions[hoja.max_row].height = min(409, max(32, lineas * 15 + 6))
        for indice, cabecera in enumerate(columnas, 1):
            hoja.column_dimensions[get_column_letter(indice)].width = 34 if cabecera in ('Trabajador', 'Cuadrilla') else 19
        ancho_texto = sum(hoja.column_dimensions[get_column_letter(i)].width for i in range(1, len(columnas) + 1)) * 0.9
        hoja.row_dimensions[2].height = max(42, ceil(len(str(hoja['A2'].value)) / ancho_texto) * 15 + 6)
        hoja.freeze_panes = 'A4'
        hoja.auto_filter.ref = f'A3:{get_column_letter(len(columnas))}{max(3, hoja.max_row)}'
        hoja.print_title_rows = '1:3'
        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.page_setup.orientation = 'landscape'
        hoja.page_setup.paperSize = hoja.PAPERSIZE_A4
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0
        libro.save(salida)
        tipo = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    elif formato == 'pdf':
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
        pagina = landscape(A4)
        documento = SimpleDocTemplate(salida, pagesize=pagina, leftMargin=24, rightMargin=24,
                                      topMargin=28, bottomMargin=32, title=titulo, author='AgroKODIT')
        estilos = getSampleStyleSheet()
        cuerpo = ParagraphStyle('CuerpoTabla', fontName='Helvetica', fontSize=8, leading=11)
        encabezado = ParagraphStyle('EncabezadoTabla', parent=cuerpo, textColor=colors.white, fontName='Helvetica-Bold')

        def texto(valor):
            if isinstance(valor, datetime):
                return valor.strftime('%d/%m/%Y %H:%M:%S')
            if isinstance(valor, date):
                return valor.strftime('%d/%m/%Y')
            if isinstance(valor, time):
                return valor.strftime('%H:%M:%S')
            return 'Información pendiente' if valor is None else str(valor)

        tabla = [[Paragraph(escape(str(c)), encabezado) for c in columnas]]
        tabla.extend([[Paragraph(escape(texto(valor)), cuerpo) for valor in fila] for fila in filas])
        if len(tabla) == 1:
            tabla.append([Paragraph('Sin registros', cuerpo)] + [''] * (len(columnas) - 1))
        pesos = [2.2 if c in ('Trabajador', 'Cuadrilla') else 1.25 if c == 'RUT' else 1 for c in columnas]
        anchos = [(pagina[0] - 48) * peso / sum(pesos) for peso in pesos]
        objeto = LongTable(tabla, colWidths=anchos, repeatRows=1, hAlign='LEFT')
        objeto.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#173f2c')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#eef5f0')]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5), ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LINEBELOW', (0, 0), (-1, 0), 0.5, colors.HexColor('#173f2c')),
        ]))

        def pie(canvas, doc):
            canvas.setFont('Helvetica', 8)
            canvas.drawString(24, 17, 'AgroKODIT - Registros autorizados según los filtros indicados')
            canvas.drawRightString(pagina[0] - 24, 17, f'Página {doc.page}')

        documento.build([Paragraph(escape(titulo), estilos['Title']),
                         Paragraph(escape(filtros or 'Todos los registros autorizados'), estilos['Normal']),
                         Spacer(1, 14), objeto], onFirstPage=pie, onLaterPages=pie)
        tipo = 'application/pdf'
    else:
        raise ValueError('Formato de exportación no admitido.')
    respuesta = HttpResponse(salida.getvalue(), content_type=tipo)
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}.{formato}"'
    return respuesta
