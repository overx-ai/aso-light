import { Link, useNavigate } from "react-router-dom";
import {
  TextInput,
  PasswordInput,
  Button,
  Paper,
  Title,
  Text,
  Container,
  Anchor,
  Stack,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { notifications } from "@mantine/notifications";
import { useAuth } from "@/lib/auth";
import { apiErrorMessage } from "@/lib/api";

// Mirrors RegisterRequest in backend/app/schemas/auth.py: bcrypt caps input
// at 72 bytes, and a non-Latin character is 2-4 UTF-8 bytes.
const PASSWORD_MIN_LENGTH = 8;
const PASSWORD_MAX_BYTES = 72;

function passwordError(value: string): string | null {
  if (value.length < PASSWORD_MIN_LENGTH)
    return `Password must be at least ${PASSWORD_MIN_LENGTH} characters`;
  if (new TextEncoder().encode(value).length > PASSWORD_MAX_BYTES)
    return `Password is too long: at most ${PASSWORD_MAX_BYTES} bytes (non-Latin characters count as 2 or more)`;
  return null;
}

interface RegisterFormValues {
  name: string;
  email: string;
  password: string;
  confirmPassword: string;
}

export default function RegisterPage() {
  const navigate = useNavigate();
  const { register } = useAuth();

  const form = useForm<RegisterFormValues>({
    initialValues: {
      name: "",
      email: "",
      password: "",
      confirmPassword: "",
    },
    validate: {
      name: (value) => (value.length >= 1 ? null : "Name is required"),
      email: (value) => (/^\S+@\S+$/.test(value) ? null : "Invalid email"),
      password: passwordError,
      confirmPassword: (value, values) =>
        value === values.password ? null : "Passwords do not match",
    },
  });

  const handleSubmit = async (values: RegisterFormValues) => {
    try {
      await register({
        name: values.name,
        email: values.email,
        password: values.password,
      });
      navigate("/");
    } catch (e) {
      notifications.show({
        title: "Registration failed",
        message: apiErrorMessage(e, "Could not create account. Please try again."),
        color: "red",
      });
    }
  };

  return (
    <Container size={420} py={80}>
      <Title ta="center" fw={700}>
        Create an account
      </Title>
      <Text c="dimmed" size="sm" ta="center" mt={5}>
        Already have an account?{" "}
        <Anchor component={Link} to="/login" size="sm">
          Sign in
        </Anchor>
      </Text>

      <Paper withBorder shadow="md" p={30} mt={30} radius="md">
        <form onSubmit={form.onSubmit(handleSubmit)}>
          <Stack>
            <TextInput
              label="Name"
              placeholder="Your name"
              {...form.getInputProps("name")}
            />
            <TextInput
              label="Email"
              placeholder="you@example.com"
              {...form.getInputProps("email")}
            />
            <PasswordInput
              label="Password"
              placeholder="Your password"
              {...form.getInputProps("password")}
            />
            <PasswordInput
              label="Confirm password"
              placeholder="Confirm your password"
              {...form.getInputProps("confirmPassword")}
            />
            <Button type="submit" fullWidth mt="md">
              Register
            </Button>
          </Stack>
        </form>
      </Paper>
    </Container>
  );
}
