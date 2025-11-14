import logging
import xml.etree.ElementTree as ET
import pandas as pd
import FreeSimpleGUI as sg
from pathlib import Path
from typing import List, Any, Dict, Optional, Tuple

# Importa as constantes da pasta local
from .constants import MAPA_FINNFE

def processar_pasta_xml(pasta_xmls: Path, window: sg.Window) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Lê arquivos XML e retorna três DataFrames: (df_nfe_totais, df_nfe_itens, df_cte_totais)."""
    logging.info('Lendo arquivos XML...')
    dados_nfe_totais: List[Dict[str, Any]] = []
    dados_nfe_itens: List[Dict[str, Any]] = []
    dados_cte_totais: List[Dict[str, Any]] = []
    ns_nfe = {'nfe': 'http://www.portalfiscal.inf.br/nfe'}
    ns_cte = {'cte': 'http://www.portalfiscal.inf.br/cte'}

    def get_text(element: Optional[ET.Element], path: str, ns: Dict, default: str = '') -> str:
        if element is None: return default
        node = element.find(path, ns)
        return node.text.strip() if node is not None and node.text is not None else default

    def get_float(element: Optional[ET.Element], path: str, ns: Dict, default: float = 0.0) -> float:
        text_val = get_text(element, path, ns, '')
        if not text_val: return default
        try:
            return float(text_val.replace(',', '.'))
        except (ValueError, TypeError):
            return default

    try:
        lista_arquivos_xml = list(pasta_xmls.glob('*.xml')) + list(pasta_xmls.glob('*.XML'))
    except FileNotFoundError: raise Exception(f"A pasta de XMLs não foi encontrada: {pasta_xmls}")

    total_files = len(lista_arquivos_xml)
    logging.info(f"Encontrados {total_files} arquivos .xml/.XML para processar.")
    window.write_event_value('-PROGRESS_UPDATE-', (0, total_files))
    if not lista_arquivos_xml: raise Exception(f"Nenhum arquivo .xml ou .XML encontrado na pasta '{pasta_xmls}'.")

    chaves_processadas: set[str] = set()
    arquivos_com_erro = 0

    for i, arquivo in enumerate(lista_arquivos_xml):
        try:
            tree = ET.parse(str(arquivo))
            root = tree.getroot()

            tag_name = root.tag.lower()

            # --- Processamento de CT-e ---
            if 'cteproc' in tag_name:
                ns = ns_cte
                inf_cte = root.find('.//cte:infCte', ns)
                if inf_cte is None:
                    logging.warning(f"Tag <infCte> não encontrada no CT-e: {arquivo.name}. Pulando.")
                    arquivos_com_erro += 1
                    continue

                chave_cte = inf_cte.attrib.get('Id', '').replace('CTe', '')
                if not chave_cte or len(chave_cte) != 44:
                    logging.warning(f"Chave CTe inválida/ausente no XML: {arquivo.name}. Chave='{chave_cte}'. Pulando.")
                    arquivos_com_erro += 1
                    continue

                if chave_cte in chaves_processadas:
                    logging.warning(f"XML DUPLICADO (mesma chave): {arquivo.name}. Pulando.")
                    window.write_event_value('-PROGRESS_UPDATE-', (i + 1, total_files))
                    continue
                chaves_processadas.add(chave_cte)

                ide = inf_cte.find('cte:ide', ns)
                emit = inf_cte.find('cte:emit', ns)
                vprest = inf_cte.find('cte:vPrest', ns)
                imp = inf_cte.find('cte:imp', ns)

                icms_element = imp.find('cte:ICMS', ns) if imp is not None else None
                icms_type_tag = next(iter(icms_element), None) if icms_element is not None else None

                cte_data = {
                    'CHV_CTE': chave_cte,
                    'NUM_CTE': get_text(ide, 'cte:nCT', ns),
                    'CNPJ_EMITENTE': get_text(emit, 'cte:CNPJ', ns),
                    'VL_DOC_CTE': get_float(vprest, 'cte:vTPrest', ns),
                    'VL_ICMS_CTE': get_float(icms_type_tag, 'cte:vICMS', ns) if icms_type_tag is not None else 0.0
                }
                dados_cte_totais.append(cte_data)

            # --- Processamento de NF-e ---
            elif 'nfeproc' in tag_name:
                ns = ns_nfe
                inf_nfe = root.find('.//nfe:infNFe', ns)
                if inf_nfe is None:
                    logging.warning(f"Tag <infNFe> não encontrada: {arquivo.name}. Pulando.")
                    arquivos_com_erro += 1
                    continue

                chave_nfe = inf_nfe.attrib.get('Id', '').replace('NFe', '')
                if not chave_nfe or len(chave_nfe) != 44:
                    logging.warning(f"Chave NFe inválida/ausente no XML: {arquivo.name}. Chave='{chave_nfe}'. Pulando.")
                    arquivos_com_erro += 1
                    continue

                if chave_nfe in chaves_processadas:
                    logging.warning(f"XML DUPLICADO (mesma chave): {arquivo.name}. Pulando.")
                    window.write_event_value('-PROGRESS_UPDATE-', (i + 1, total_files))
                    continue
                chaves_processadas.add(chave_nfe)

                ide = inf_nfe.find('nfe:ide', ns)
                emit = inf_nfe.find('nfe:emit', ns)
                dest = inf_nfe.find('nfe:dest', ns)

                numero_nf = get_text(ide, 'nfe:nNF', ns)

                fin_nfe_code = get_text(ide, 'nfe:finNFe', ns, default='1')
                tipo_nota_texto = MAPA_FINNFE.get(fin_nfe_code, 'Desconhecido')

                cnpj_emitente = get_text(emit, 'nfe:CNPJ', ns, default=get_text(emit, 'nfe:CPF', ns))

                cnpj_dest = get_text(dest, 'nfe:CNPJ', ns)
                cpf_dest = get_text(dest, 'nfe:CPF', ns)

                tipo_dest = 'OUTRO'
                if cnpj_dest and cnpj_dest.isdigit() and len(cnpj_dest) >= 14:
                    tipo_dest = 'PJ'
                elif cpf_dest and cpf_dest.isdigit() and len(cpf_dest) >= 11:
                    tipo_dest = 'PF'

                icms_tot_element = root.find('.//nfe:ICMSTot', ns)
                dados_impostos: Dict[str, float] = {
                    'VL_DOC_XML': round(get_float(icms_tot_element, 'nfe:vNF', ns), 2),
                    'ICMS_XML': round(get_float(icms_tot_element, 'nfe:vICMS', ns), 2),
                    'ICMS_ST_XML': round(get_float(icms_tot_element, 'nfe:vST', ns), 2),
                    'IPI_XML': round(get_float(icms_tot_element, 'nfe:vIPI', ns), 2),
                    'IPI_DEVOL_XML': round(get_float(icms_tot_element, 'nfe:vIPIDevol', ns), 2),
                    'FCP_ST_XML': round(get_float(icms_tot_element, 'nfe:vFCPST', ns), 2),
                    'ICMS_SN_XML': 0.0,
                    'ICMS_MONO_XML': 0.0
                }

                cfops_set: set[str] = set()
                cest_set: set[str] = set()
                icms_sn_total_itens: float = 0.0
                icms_mono_total_itens: float = 0.0

                itens_list = root.findall('.//nfe:det', ns)
                if not itens_list:
                    logging.warning(f"Nenhum item (<det>) encontrado no XML: {chave_nfe}. Pulando itens.")

                for item in itens_list:
                    prod = item.find('nfe:prod', ns)
                    imposto = item.find('nfe:imposto', ns)
                    if prod is None or imposto is None: continue

                    cfop_text = get_text(prod, 'nfe:CFOP', ns); cfops_set.add(cfop_text)
                    cest_code = get_text(prod, 'nfe:CEST', ns); cest_set.add(cest_code)

                    cst_icms_xml = ''; vlr_bc_icms_xml = 0.0; p_icms_xml = 0.0
                    vlr_icms_sn_item = 0.0

                    icms_element = imposto.find('nfe:ICMS', ns)
                    if icms_element is not None:
                        icms_type_tag = next(iter(icms_element), None)
                        if icms_type_tag is not None:
                            cst_icms_xml = get_text(icms_type_tag, 'nfe:CST', ns, default=get_text(icms_type_tag, 'nfe:CSOSN', ns))
                            vlr_bc_icms_xml = get_float(icms_type_tag, 'nfe:vBC', ns)
                            p_icms_xml_raw = get_float(icms_type_tag, 'nfe:pICMS', ns)
                            if p_icms_xml_raw > 0: p_icms_xml = round(p_icms_xml_raw / 100.0, 4)
                            vlr_icms_sn_item = get_float(icms_type_tag, 'nfe:vCredICMSSN', ns)

                    icms_sn_total_itens += vlr_icms_sn_item

                    vlr_icms_mono_item = 0.0
                    vlr_icms_mono_item += get_float(imposto.find('.//nfe:vICMSMono', ns), '.', ns)
                    vlr_icms_mono_item += get_float(imposto.find('.//nfe:vICMSMonoOp', ns), '.', ns)
                    vlr_icms_mono_item += get_float(imposto.find('.//nfe:vICMSMonoDifer', ns), '.', ns)
                    vlr_icms_mono_item += get_float(imposto.find('.//nfe:vICMSMonoRet', ns), '.', ns)
                    icms_mono_total_itens += vlr_icms_mono_item

                    vlr_unit_base = get_float(prod, 'nfe:vUnCom', ns); quantidade = get_float(prod, 'nfe:qCom', ns); vlr_frete_item = get_float(prod, 'nfe:vFrete', ns); vlr_seguro_item = get_float(prod, 'nfe:vSeg', ns); vlr_desconto_item = get_float(prod, 'nfe:vDesc', ns); vlr_outras_desp = get_float(prod, 'nfe:vOutro', ns)
                    vlr_icms_item = get_float(imposto.find('.//nfe:vICMS', ns), '.', ns); vlr_icms_st_item = get_float(imposto.find('.//nfe:vICMSST', ns), '.', ns); vlr_fcp_st_item = get_float(imposto.find('.//nfe:vFCPST', ns), '.', ns); vlr_pis_item = get_float(imposto.find('.//nfe:vPIS', ns), '.', ns); vlr_cofins_item = get_float(imposto.find('.//nfe:vCOFINS', ns), '.', ns)

                    vlr_ipi_item = get_float(imposto.find('.//nfe:vIPI', ns), '.', ns)
                    imposto_devol = item.find('nfe:impostoDevol', ns)
                    vlr_ipi_devolvido_item = 0.0
                    if imposto_devol is not None:
                        vlr_ipi_devolvido_item = get_float(imposto_devol, 'nfe:IPI/nfe:vIPIDevol', ns)
                    vlr_ipi_item = vlr_ipi_item + vlr_ipi_devolvido_item

                    vlr_prod_base = get_float(prod, 'nfe:vProd', ns)

                    vlr_prod_calculado = round(vlr_prod_base + vlr_ipi_item + vlr_icms_st_item + vlr_fcp_st_item + vlr_frete_item + vlr_seguro_item - vlr_desconto_item + vlr_outras_desp, 2)

                    icms_a_deduzir = 0.0
                    if vlr_icms_mono_item == 0.0:
                        icms_a_deduzir = round(vlr_icms_item, 2) + round(vlr_icms_sn_item, 2)

                    bc_pis_cofins_item = round(
                        vlr_prod_calculado -
                        icms_a_deduzir -
                        round(vlr_icms_st_item, 2) -
                        round(vlr_fcp_st_item, 2) -
                        round(vlr_ipi_item, 2),
                    2)

                    item_data: Dict[str, Any] = {
                        'CHV_NFE': chave_nfe, 'CNPJ_EMITENTE': cnpj_emitente, 'N_ITEM': item.attrib.get('nItem', ''),
                        'TIPO_NOTA': tipo_nota_texto,
                        'TIPO_DESTINATARIO': tipo_dest,
                        'COD_PROD': get_text(prod, 'nfe:cProd', ns), 'DESC_PROD': get_text(prod, 'nfe:xProd', ns),
                        'NCM': get_text(prod, 'nfe:NCM', ns),
                        'CEST': cest_code,
                        'cBenef': get_text(prod, 'nfe:cBenef', ns),
                        'CFOP': cfop_text,
                        'QTD': quantidade,
                        'UNID': get_text(prod, 'nfe:uCom', ns),
                        'VLR_UNIT': vlr_unit_base,
                        'VLR_PROD': vlr_prod_calculado,
                        'DESPESA_XML': round(vlr_outras_desp, 2),
                        'VLR_ICMS': round(vlr_icms_item, 2),
                        'VLR_ICMS_ST': round(vlr_icms_st_item, 2),
                        'VLR_FCP_ST': round(vlr_fcp_st_item, 2),
                        'VLR_IPI': round(vlr_ipi_item, 2),
                        'VLR_PIS': round(vlr_pis_item, 2),
                        'VLR_COFINS': round(vlr_cofins_item, 2),
                        'VLR_ICMS_SN': round(vlr_icms_sn_item, 2),
                        'VLR_ICMS_MONO': round(vlr_icms_mono_item, 2),
                        'BC_PIS_COFINS_CALC': bc_pis_cofins_item if bc_pis_cofins_item > 0 else 0.0,
                        'VLR_TOTAL_NF': dados_impostos['VL_DOC_XML'],
                        'CST_ICMS_XML': cst_icms_xml,
                        'VLR_BC_ICMS_XML': round(vlr_bc_icms_xml, 2),
                        'pICMS_XML': p_icms_xml
                    }
                    dados_nfe_itens.append(item_data)

                dados_impostos['ICMS_SN_XML'] = round(icms_sn_total_itens, 2)
                dados_impostos['ICMS_MONO_XML'] = round(icms_mono_total_itens, 2)

                linha_completa: Dict[str, Any] = {
                    'CHV_NFE': chave_nfe,
                    'NUM_NF': numero_nf,
                    'CNPJ_EMITENTE': cnpj_emitente,
                    'CFOP_XML': '/'.join(sorted(list(filter(None, cfops_set)))) if cfops_set else '',
                    'CEST_XML': '/'.join(sorted(list(filter(None, cest_set)))) if cest_set else '',
                    'TIPO_NOTA': tipo_nota_texto
                }
                linha_completa.update(dados_impostos)
                dados_nfe_totais.append(linha_completa)
            else:
                logging.warning(f"XML com tipo raiz desconhecido '{root.tag}': {arquivo.name}. Pulando.")
                arquivos_com_erro += 1
                continue

        except ET.ParseError:
            logging.warning(f"Ignorando XML mal formatado: {arquivo.name}");
            window.write_event_value('-XML_PARSE_ERROR-', arquivo.name);
            arquivos_com_erro += 1
            continue
        except Exception as e:
            logging.error(f"Erro inesperado ao processar o XML {arquivo.name}: {e}");
            arquivos_com_erro += 1
            continue

        window.write_event_value('-PROGRESS_UPDATE-', (i + 1, total_files))

    if not dados_nfe_totais and not dados_cte_totais:
        logging.warning("Nenhum XML de NF-e ou CT-e válido foi processado.")

    if arquivos_com_erro > 0:
        logging.warning(f"{arquivos_com_erro} de {total_files} arquivos XML não puderam ser processados devido a erros.")

    logging.info(f"Processamento de XMLs concluído. NF-es: {len(dados_nfe_totais)}, CT-es: {len(dados_cte_totais)}.")
    df_nfe_totais = pd.DataFrame(dados_nfe_totais)
    df_nfe_itens = pd.DataFrame(dados_nfe_itens)
    df_cte_totais = pd.DataFrame(dados_cte_totais)

    if not df_nfe_totais.empty:
        df_nfe_totais.drop_duplicates(subset=['CHV_NFE'], keep='first', inplace=True)
    if not df_nfe_itens.empty:
        df_nfe_itens.drop_duplicates(subset=['CHV_NFE', 'N_ITEM'], keep='first', inplace=True)
    if not df_cte_totais.empty:
        df_cte_totais.drop_duplicates(subset=['CHV_CTE'], keep='first', inplace=True)

    return df_nfe_totais, df_nfe_itens, df_cte_totais
