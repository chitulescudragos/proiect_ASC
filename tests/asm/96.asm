.bss
n:          .space 4
.section .rodata
citire:     .asciz "%ld"
afisare:    .asciz "%ld\n"
eroare:     .asciz "Date invalide sau memorie insuficientă."

.text
.globl perfect, main

perfect:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx

    cmpl  $2, 8(%ebp)
    jl    imperfect
    movl  $1, %ebx
    movl  $2, %ecx

pereche:
    movl  8(%ebp), %eax
    xorl  %edx, %edx
    divl  %ecx
    cmpl  %ecx, %eax
    jb    compara
    testl %edx, %edx
    jnz   urmatorul
    addl  %ecx, %ebx
    cmpl  %ecx, %eax
    je    compara
    addl  %eax, %ebx
    cmpl  8(%ebp), %ebx
    ja    imperfect
urmatorul:
    incl  %ecx
    jmp   pereche

compara:
    xorl  %eax, %eax
    cmpl  8(%ebp), %ebx
    sete  %al
    jmp   gata
imperfect:
    xorl  %eax, %eax
gata:
    popl  %ebx
    leave
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    subl  $4, %esp

    xorl  %ebx, %ebx
    pushl $n
    pushl $citire
    call  scanf
    addl  $8, %esp
    cmpl  $1, %eax
    jne   invalid
    cmpl  $0, n
    jl    invalid
    je    scrie

    pushl $4
    pushl n
    call  calloc
    addl  $8, %esp
    testl %eax, %eax
    jz    invalid
    movl  %eax, %esi

    xorl  %edi, %edi
citeste:
    leal  (%esi,%edi,4), %eax
    pushl %eax
    pushl $citire
    call  scanf
    addl  $8, %esp
    cmpl  $1, %eax
    jne   vector_incomplet
    incl  %edi
    cmpl  n, %edi
    jl    citeste

    xorl  %edi, %edi
numara:
    subl  $4, %esp
    pushl (%esi,%edi,4)
    call  perfect
    addl  $8, %esp
    addl  %eax, %ebx
    incl  %edi
    cmpl  n, %edi
    jl    numara

    subl  $4, %esp
    pushl %esi
    call  free
    addl  $8, %esp
scrie:
    pushl %ebx
    pushl $afisare
    call  printf
    addl  $8, %esp
    xorl  %eax, %eax
    jmp   sfarsit

vector_incomplet:
    subl  $4, %esp
    pushl %esi
    call  free
    addl  $8, %esp
invalid:
    subl  $4, %esp
    pushl $eroare
    call  puts
    addl  $8, %esp
    movl  $1, %eax
sfarsit:
    addl  $4, %esp
    popl  %edi
    popl  %esi
    popl  %ebx
    leave
    ret
