.equ capacitate, 256
.bss
linie:  .space capacitate
.section .rodata
format: .asciz "%d\n"

.text
.globl main, atoi
.hidden atoi

atoi:
    pushl %ebx
    movl  8(%esp), %edx
    xorl  %eax, %eax
    xorl  %ebx, %ebx

sari_spatii:
    movzbl (%edx), %ecx
    cmpb  $' ', %cl
    je    avanseaza
    cmpb  $9, %cl
    jb    semn
    cmpb  $13, %cl
    ja    semn
avanseaza:
    incl  %edx
    jmp   sari_spatii

semn:
    cmpb  $'-', %cl
    sete  %bl
    je    dupa_semn
    cmpb  $'+', %cl
    jne   cifre
dupa_semn:
    incl  %edx

cifre:
    movzbl (%edx), %ecx
    subl  $'0', %ecx
    cmpl  $9, %ecx
    ja    aplica_semn

    imull $10, %eax
    jo    depasire
    subl  %ecx, %eax
    jo    depasire
    incl  %edx
    jmp   cifre

aplica_semn:
    testl %ebx, %ebx
    jnz   gata
    negl  %eax
    jno   gata
depasire:
    xorl  %eax, %eax
gata:
    popl  %ebx
    ret

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $12, %esp
    pushl stdin
    pushl $capacitate
    pushl $linie
    call  fgets
    testl %eax, %eax
    jz    fara_linie

    call  atoi
    addl  $8, %esp
    pushl %eax
    pushl $format
    call  printf
    xorl  %eax, %eax
    leave
    ret
fara_linie:
    movl  $1, %eax
    leave
    ret
