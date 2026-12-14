from rest_framework.pagination import PageNumberPagination


class Paginacion(PageNumberPagination):
    page_size = 25
    page_query_param = "pagina"
    page_size_query_param = "por_pagina"
    max_page_size = 100
    invalid_page_message = "Página inválida."
